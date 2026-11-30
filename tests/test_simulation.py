"""Nine days of the integration against a fake National Grid, checked against the true usage.

The integration polls every 15 minutes from Oct 28 to Nov 6, 2026, starting as a fresh install with history back
to Sept 1. Along the way it meets:
  * the end of daylight saving time (Nov 1: the 1:00 AM hour happens twice)
  * a 3-hour meter outage that never shows up in the real-time feed (settled data fills it in later)
  * a 6-hour outage of the settled-data service, and a 1-hour outage of everything
  * Home Assistant switched off for 36 hours, then started again from scratch
  * a new bill arriving mid-month (its period must be repriced)
  * solar export every midday

At the end every statistic must be continuous, its running totals must add up, settled hours must match the
truth exactly, and every cost must equal energy x that hour's rate. The sensors are read through hass.states
after every poll.
"""

from datetime import UTC, datetime, timedelta
import math

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import list_statistic_ids, statistics_during_period
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from py_nationalgrid import NationalGridError
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.nationalgrid.const import HISTORY_VERSION, STATISTICS

from .conftest import set_up
from .fake_national_grid import TZ, FakeNationalGrid, local, usage

HOUR, QUARTER = timedelta(hours=1), timedelta(minutes=15)
START, END = local(2026, 10, 28), local(2026, 11, 6)
METER_OUTAGE = (local(2026, 10, 31, 9), local(2026, 10, 31, 12))  # missing from the real-time feed only
SETTLED_DOWN = (local(2026, 10, 30, 6), local(2026, 10, 30, 12))
ALL_DOWN = (local(2026, 11, 5, 14), local(2026, 11, 5, 15))
HA_OFF = (local(2026, 11, 2, 8), local(2026, 11, 3, 20))
NEW_BILL_AT = local(2026, 11, 4, 9)
NEW_BILL = {
    "readFromDate": "2026-10-30T00:00:00",
    "readDate": "2026-11-03T00:00:00",
    "totalKwh": 100,
    "totalCharges": 35.0,
}
POWER, TODAY = "sensor.national_grid_123_grid_power", "sensor.national_grid_123_energy_imported_today"


def within(window):
    """True while the frozen clock is inside (start, end)."""
    return window[0] <= dt_util.utcnow() < window[1]


class Scenario(FakeNationalGrid):
    """The fake National Grid with this scenario's outages and new bill."""

    async def get_electric_bill_history(self, account, customer):
        bills = await super().get_electric_bill_history(account, customer)
        return ([NEW_BILL] if self.now() >= NEW_BILL_AT else []) + bills

    async def get_ami_energy_usages(self, *args, **kwargs):
        if within(SETTLED_DOWN) or within(ALL_DOWN):
            raise NationalGridError("504 Gateway Timeout")
        return await super().get_ami_energy_usages(*args, **kwargs)

    async def get_interval_reads(self, *args):
        if within(ALL_DOWN):
            raise NationalGridError("connection reset")
        return await super().get_interval_reads(*args)

    def realtime_value(self, start):
        if METER_OUTAGE[0] <= start < METER_OUTAGE[1]:
            return None
        return super().realtime_value(start)


def expected_rate(bills, hour):
    """The $/kWh an hour should be priced at: its bill period's rate, else the blend of the last three bills."""
    for bill in bills:
        start = datetime.fromisoformat(bill["readFromDate"]).replace(tzinfo=TZ)
        end = datetime.fromisoformat(bill["readDate"]).replace(tzinfo=TZ)
        if start <= hour < end:
            return bill["totalCharges"] / bill["totalKwh"]
    recent = bills[:3]
    return round(sum(b["totalCharges"] for b in recent) / sum(b["totalKwh"] for b in recent), 4)


async def test_nine_days(hass: HomeAssistant, freezer, config_entry, national_grid, monkeypatch):
    """Poll through the whole scenario, then check every stored hour against the truth."""
    fake = Scenario()
    monkeypatch.setattr("custom_components.nationalgrid.coordinator.NationalGridClient", fake.client)
    problems, failures, today_seen = [], 0, {}
    freezer.move_to(START)
    assert await set_up(hass, config_entry)

    while dt_util.utcnow() < END - QUARTER:
        freezer.tick(QUARTER)
        if within(HA_OFF):
            if config_entry.state is ConfigEntryState.LOADED:
                assert await hass.config_entries.async_unload(config_entry.entry_id)
            continue
        if config_entry.state is not ConfigEntryState.LOADED:
            assert await set_up(hass, config_entry)  # a fresh start: in-memory state gone, statistics kept
        else:
            # A second past the quarter: the coordinator's next refresh is due a few microseconds after it.
            async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
            await hass.async_block_till_done(wait_background_tasks=True)  # scheduled refreshes are background tasks
            await async_wait_recording_done(hass)
        power, today = hass.states.get(POWER).state, hass.states.get(TODAY).state
        if power == STATE_UNAVAILABLE:
            failures += 1  # expected during the outage of everything
            continue
        day = dt_util.now().date()
        if today_seen.get(day, -1) > float(today) + 1e-9:  # a drop would be counted twice by Home Assistant
            problems.append(f"'Energy imported today' went down at {dt_util.now()}")
        today_seen[day] = float(today)
        if power in ("unknown", None):
            problems.append(f"'Grid power' had no value at {dt_util.now()}")

    ids = {key: f"nationalgrid:123_{key}" for key in STATISTICS}
    stats = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, local(2026, 1, 1), None, set(ids.values()), "hour", None, {"state", "sum"}
    )
    series = {key: {row["start"]: row for row in stats.get(statistic_id, [])} for key, statistic_id in ids.items()}
    listed = await get_instance(hass).async_add_executor_job(list_statistic_ids, hass)
    if any(item["statistic_id"].startswith("nationalgrid:456") for item in listed):
        problems.append("the gas meter got statistics")

    energy, export, cost = series["energy"], series["return"], series["cost"]
    hours = sorted(energy)
    bills = [NEW_BILL, *fake.bills]
    # Hours whose settled data existed at the last daily correction (Nov 5, midnight) must be exact by now.
    settled_until = (local(2026, 11, 5) - fake.settled_lag).timestamp()
    exact = 0
    for i, ts in enumerate(hours):
        hour = datetime.fromtimestamp(ts, UTC)
        if i and ts - hours[i - 1] != 3600:
            problems.append(f"gap or duplicate before {hour}")
        for key, rows in series.items():
            if ts not in rows:
                problems.append(f"{key} has no row for {hour}")
                continue
            previous = rows[hours[i - 1]]["sum"] if i else 0.0
            if not math.isclose(rows[ts]["sum"], previous + rows[ts]["state"], abs_tol=1e-6):
                problems.append(f"{key} running total jumps at {hour}")
        rate = expected_rate(bills, hour)
        if ts in cost and not math.isclose(cost[ts]["state"], energy[ts]["state"] * rate, abs_tol=1e-6):
            problems.append(f"cost at {hour} isn't energy x {rate}")
        if ts + 3600 <= settled_until:
            net = sum(usage(hour + k * QUARTER) for k in range(4))
            imported, exported = (net, 0.0) if net >= 0 else (0.0, -net)
            if math.isclose(energy[ts]["state"], imported, abs_tol=1e-6) and math.isclose(
                export[ts]["state"], exported, abs_tol=1e-6
            ):
                exact += 1
            else:
                problems.append(f"settled hour {hour.astimezone(TZ)} isn't exact")

    night = [ts for ts in hours if local(2026, 11, 1, 0).timestamp() <= ts < local(2026, 11, 1, 3).timestamp()]
    if len(night) != 4:
        problems.append(f"the night the clocks changed has {len(night)} hours, not 4")
    if config_entry.data.get("history") != HISTORY_VERSION:
        problems.append("the full history import never finished")
    assert datetime.fromtimestamp(hours[0], UTC) == fake.install
    assert exact > 1000, f"only {exact} settled hours were checked"
    assert fake.calls.count("get_interval_reads") > 650, "the integration didn't poll every 15 minutes"
    assert failures > 0, "the outage of everything should have made at least one update fail"
    assert not problems, "\n".join(problems[:25])
