"""What National Grid sends that isn't usable: numbers that aren't numbers, and errors carrying account details.

National Grid's replies are taken as they come, so a bill, a settled reading or a real-time read could hold NaN,
infinity, text or nothing where a number belongs. None of that may reach the statistics (one bad row spoils every
running total after it) or the sensors. And py-nationalgrid's error messages can include request addresses and
parts of the reply, so the log must name an error by its type and HTTP status only.
"""

from datetime import timedelta
import logging
import math

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from py_nationalgrid import NationalGridError
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.nationalgrid.const import STATISTICS
from custom_components.nationalgrid.coordinator import _describe, _finite

from .conftest import set_up
from .fake_national_grid import TZ, FakeNationalGrid, local

SECRET = "ACCOUNT-8675309"  # stands for anything private in an error's message: it must never be logged
NAN, INF = float("nan"), float("inf")
QUARTER = timedelta(minutes=15)
BAD_VALUES = [NAN, INF, -INF, "abc", "nan", None]
RATE = "sensor.national_grid_123_effective_rate"


class LeakyError(NationalGridError):
    """Like py-nationalgrid's RestAPIError: an HTTP status, and a message with the request and reply in it."""

    status = 503

    def __str__(self):
        return f"REST request failed\nRequest: GET https://example.invalid/accounts/{SECRET}\nResponse: {SECRET}"


def bill(start, end, kwh, charges):
    """One bill as National Grid sends it."""
    return {
        "readFromDate": f"{start}T00:00:00",
        "readDate": f"{end}T00:00:00",
        "totalKwh": kwh,
        "totalCharges": charges,
    }


BILLS = [  # newest first, like National Grid; only the last two are usable
    bill("2026-10-01", "2026-10-30", "NaN", 50.0),
    bill("2026-09-01", "2026-10-01", 400, INF),
    bill("2026-08-01", "2026-09-01", 500, -20.0),
    bill("2026-07-01", "2026-08-01", None, 10.0),
    bill("2026-06-01", "2026-07-01", 0, 0.0),  # no usage: normal, and skipped too
    bill("2026-05-01", "2026-06-01", "500", "150.0"),  # numbers as text are fine
    bill("2026-04-01", "2026-05-01", 500, 100.0),
]
BLENDED = round(250.0 / 1000, 4)


def value_for(start):
    """Import at night, export (negative) at midday, and a bad value in one slot an hour from 3 AM to 6 AM local."""
    local_start = start.astimezone(TZ)
    if 3 <= local_start.hour < 6 and local_start.minute == 30:
        return BAD_VALUES[int(start.timestamp() // 3600) % len(BAD_VALUES)]
    return -0.3 if 10 <= local_start.hour < 15 else 0.25


class BadData(FakeNationalGrid):
    """National Grid with bad numbers mixed into its bills, settled readings and real-time reads."""

    def __init__(self):
        """History from Oct 10, inside the newest (unusable) bill."""
        super().__init__()
        self.install = local(2026, 10, 10)
        self.bills = BILLS

    def settled_value(self, start):
        return value_for(start)

    def realtime_value(self, start):
        return value_for(start)


async def poll(hass: HomeAssistant, freezer, until):
    """Let the integration poll every 15 minutes until `until`."""
    while dt_util.utcnow() < until:
        freezer.tick(QUARTER)
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
        await hass.async_block_till_done(wait_background_tasks=True)
        await async_wait_recording_done(hass)


async def statistics(hass: HomeAssistant):
    """Every stored row of meter 123's four statistics, as {key: [rows, oldest first]}."""
    ids = {key: f"nationalgrid:123_{key}" for key in STATISTICS}
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, local(2026, 1, 1), None, set(ids.values()), "hour", None, {"state", "sum"}
    )
    return {key: rows.get(statistic_id, []) for key, statistic_id in ids.items()}


def test_helpers():
    """Numbers and numeric text are kept (negative too); NaN, infinity, None and text are refused. Errors are
    named by type and HTTP status only."""
    values = [1, "2.5", -3.0, NAN, INF, -INF, None, "abc", "nan", []]
    assert [_finite(v) for v in values] == [1.0, 2.5, -3.0, None, None, None, None, None, None, None]
    assert _describe(LeakyError()) == "LeakyError (HTTP 503)"
    assert _describe(TimeoutError("x")) == "TimeoutError"


async def test_bad_numbers(hass: HomeAssistant, freezer, config_entry, monkeypatch):
    """Three days of polls with bad numbers mixed in: every stored value and sensor state is a finite number."""
    fake = BadData()
    monkeypatch.setattr("custom_components.nationalgrid.coordinator.NationalGridClient", fake.client)
    freezer.move_to(local(2026, 11, 3, 0, 15))
    assert await set_up(hass, config_entry)
    assert float(hass.states.get(RATE).state) == BLENDED  # from the usable bills only
    await poll(hass, freezer, local(2026, 11, 6))

    rows = await statistics(hass)
    assert all(rows.values())
    for key, series in rows.items():
        total = 0.0
        for row in series:
            assert math.isfinite(row["state"]) and row["state"] >= 0, f"{key} holds {row['state']}"
            total += row["state"]
            assert math.isclose(row["sum"], total, abs_tol=1e-6), f"{key} running total jumps at {row['start']}"

    # Oct 15 is in the newest bill, whose kWh isn't a number: priced at the blended rate instead.
    by_start = {key: {row["start"]: row["state"] for row in series} for key, series in rows.items()}
    hour = local(2026, 10, 15, 20).timestamp()
    assert math.isclose(by_start["cost"][hour], by_start["energy"][hour] * BLENDED, abs_tol=1e-9)
    # Midday readings are negative: export, counted in the "return" statistic.
    assert math.isclose(by_start["return"][local(2026, 11, 2, 12).timestamp()], 1.2, abs_tol=1e-9)

    for entity_id in ("sensor.national_grid_123_grid_power", "sensor.national_grid_123_energy_imported_today"):
        assert math.isfinite(float(hass.states.get(entity_id).state))


@pytest.mark.parametrize("failing", ["get_electric_bill_history", "get_ami_energy_usages", "get_interval_reads"])
async def test_errors_keep_their_message_out_of_the_log(
    hass: HomeAssistant, config_entry, national_grid, failing, caplog
):
    """Bill, settled and real-time errors are logged by type and status, never with their message."""
    caplog.set_level(logging.DEBUG)  # every logger, Home Assistant's own included
    national_grid.errors[failing] = LeakyError()
    await set_up(hass, config_entry)
    if failing == "get_interval_reads":
        assert config_entry.state is ConfigEntryState.SETUP_RETRY  # no usage at all: setup is retried
    assert "LeakyError (HTTP 503)" in caplog.text
    assert SECRET not in caplog.text
