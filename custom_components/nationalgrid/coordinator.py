"""Fetches usage from National Grid and keeps the Energy dashboard statistics up to date.

National Grid offers two kinds of usage data, both through the py-nationalgrid library:

* Real-time reads: 15-minute intervals, available soon after each interval (how soon is up to National Grid),
  but provisional (they can be a little off) and only kept for about a week.
* Settled data: the exact meter readings, published a day or two later and kept for the life of the meter.

Every 15 minutes the coordinator turns these into four hourly long-term statistics per meter (energy imported,
energy exported, cost and export credit), which is the format the Energy dashboard reads. New hours are appended
from real-time reads, and hours are rewritten with settled data once it exists: the whole history on a new
install, the last few days once a day, and a bill period whenever a new bill arrives (so it gets the bill's rate).

Each statistic row carries a running total ("sum"). Whenever hours are rewritten, every row after them is
rewritten too, so the running totals always add up.

Numbers from National Grid are checked before any arithmetic: a value that isn't a finite number (missing, text,
NaN or infinity) is skipped rather than written to the statistics, where it would spoil every running total after
it. Errors are logged by type and HTTP status only, since the library's messages can carry request addresses and
pieces of National Grid's replies (account numbers, usage).
"""

from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from functools import partial
import logging
import math
from typing import NamedTuple, TypedDict, override

from aiohttp import ClientError
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util, slugify
from homeassistant.util.unit_conversion import EnergyConverter
from py_nationalgrid import (
    CannotConnectError,
    InvalidAuthError,
    NationalGridClient,
    NationalGridConfig,
    NationalGridError,
    create_cookie_jar,
)
from py_nationalgrid.models import ElectricBillRecord, Meter

from .const import (
    DOMAIN,
    EPOCH,
    FILL_GRACE,
    HISTORY_VERSION,
    HOUR,
    QUARTER,
    RATES_EVERY,
    REALTIME_DAYS,
    RETRY_AFTER_EMPTY,
    RETRY_AFTER_ERROR,
    SETTLE,
    STATISTICS,
)

_LOGGER = logging.getLogger(__name__)

# Errors that mean "National Grid couldn't be reached or answered badly": the update is retried next poll.
NET_ERRORS = (CannotConnectError, NationalGridError, ClientError, TimeoutError)

type NationalGridConfigEntry = ConfigEntry[NationalGridCoordinator]


class MeterRecord(Meter):
    """An electric smart meter as National Grid reports it, plus the numbers of the account it belongs to."""

    premise: str
    account: str
    customer: str


class Read(TypedDict):
    """One real-time read, as the sensors and diagnostics use it: its interval and its kWh (negative = export)."""

    start: datetime
    end: datetime
    value: float


class Bill(NamedTuple):
    """A bill a rate can be worked out from: its period and its totals, already checked to be usable numbers."""

    start: datetime
    end: datetime
    charges: float
    kwh: float


type BillPeriod = tuple[datetime, datetime, float]  # (start, end, $/kWh)
type Hours = dict[datetime, tuple[float, float]]  # hour -> (kWh imported, kWh exported)
type StoredHours = dict[float, tuple[float, float]]  # hour's timestamp -> (kWh imported, kWh exported)
type Last = dict[str, tuple[datetime, float]]  # statistic key -> (start of its last hour, running total)


def _describe(err: BaseException) -> str:
    """Name an error for the log without its message: py-nationalgrid's messages can include request addresses
    and parts of National Grid's reply, which hold account numbers and usage."""
    status = getattr(err, "status", None)
    return f"{type(err).__name__} (HTTP {status})" if isinstance(status, int) else type(err).__name__


def _finite(value: object) -> float | None:
    """Return `value` as a float, or None if it isn't a finite number (missing, text, NaN or infinity)."""
    try:
        number = float(value)  # type: ignore[arg-type]  # anything float() refuses counts as missing
    except TypeError, ValueError:
        return None
    return number if math.isfinite(number) else None


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Turn National Grid's errors into the ones Home Assistant acts on.

    They're raised `from None`: Home Assistant's debug log prints the full chain of a failed setup, and the
    library's own error would bring its message (request addresses, account numbers) along with it.
    """
    try:
        yield
    except InvalidAuthError as err:
        # makes Home Assistant ask for the password again
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="auth_failed", translation_placeholders={"error": _describe(err)}
        ) from None
    except NET_ERRORS as err:
        # logged once, and tried again at the next poll (during setup, Home Assistant retries the setup instead)
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": _describe(err)},
        ) from None


def _local(value: str | datetime) -> datetime:
    """Parse an ISO timestamp (or take a datetime), treating one without an offset as Home Assistant's local time."""
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    return value.replace(tzinfo=dt_util.get_default_time_zone()) if value.tzinfo is None else value


def _hour(value: str | datetime) -> datetime:
    """Return the start of the hour containing `value`, in UTC.

    Hour math is done in UTC on purpose: in local time, adding an hour at the end of daylight saving time skips
    the repeated 1:00 AM hour.
    """
    return _local(value).astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def _split(net_kwh: float) -> tuple[float, float]:
    """Split a net reading (positive = taken from the grid, negative = sent to it) into (imported, exported)."""
    return (net_kwh, 0.0) if net_kwh >= 0 else (0.0, -net_kwh)


class RealtimeHour:
    """The real-time reads that fall in one hour, added up: kWh imported, kWh exported, and how much of the hour
    the reads cover (an hour is only used as-is once its four 15-minute reads are in)."""

    def __init__(self) -> None:
        """Start with nothing counted."""
        self.imported = 0.0
        self.exported = 0.0
        self.covered = timedelta()

    def add(self, value: float, duration: timedelta) -> None:
        """Add one read. National Grid reports export as a negative value."""
        if value >= 0:
            self.imported += value
        else:
            self.exported += -value
        self.covered += duration

    @property
    def complete(self) -> bool:
        """True once the reads cover the whole hour."""
        return self.covered >= HOUR


class NationalGridCoordinator(DataUpdateCoordinator[dict[str, list[Read]]]):
    """One per National Grid login. Polls every 15 minutes; `data` maps each meter to its recent real-time reads."""

    config_entry: NationalGridConfigEntry

    def __init__(self, hass: HomeAssistant, entry: NationalGridConfigEntry) -> None:
        """Set up the National Grid client. Meters are found in _async_setup, before the first update."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=QUARTER)
        config = NationalGridConfig(username=entry.data[CONF_USERNAME], password=entry.data[CONF_PASSWORD])
        # National Grid's sign-in needs cookies stored unquoted, which create_cookie_jar() sets up.
        self.session = async_create_clientsession(hass, cookie_jar=create_cookie_jar())
        self.api = NationalGridClient(config, session=self.session)
        self.meters: dict[str, MeterRecord] = {}  # service point -> meter details plus its account's numbers
        self.rates: dict[str, tuple[list[BillPeriod], float]] = {}  # account -> (bill periods, blended $/kWh)
        self._rewrite: dict[str, datetime] = {}  # service point -> rewrite its statistics from this hour onwards
        self._history_done: set[str] = set()  # meters whose full history import has finished
        self._today: date | None = None  # local date of the last update, to spot the first update of each day
        # "Long ago", so the first poll fetches bill history and is allowed to ask for settled data.
        self._rates_checked = datetime.min.replace(tzinfo=UTC)
        self._settled_retry = datetime.min.replace(tzinfo=UTC)  # don't ask for settled data again before this
        # Which optional services are failing right now, so each problem is logged once (warning) and its
        # recovery once (info), not at every poll.
        self._failing: set[str] = set()

    @override
    async def _async_setup(self) -> None:
        """Find the meters, once per start: Home Assistant runs this just before the first update."""
        with _translate_errors():
            await self._find_meters()

    @override
    async def _async_update_data(self) -> dict[str, list[Read]]:
        """Run one poll: refresh rates when due, then update every meter's statistics."""
        entry = self.config_entry
        with _translate_errors():
            if dt_util.utcnow() - self._rates_checked > RATES_EVERY:
                await self._update_rates()
            today = dt_util.now().date()
            if self._today != today:
                if self._today is not None:
                    # Once a day, pick up meters added to (or removed from) the login. The first update of a start
                    # doesn't need to: _async_setup has just found them.
                    await self._find_meters()
                    self._remove_stale_devices()
                # First update of the day: swap the last few days of real-time estimates for settled data.
                self._today = today
                for service_point in self.meters:
                    self._rewrite_from(service_point, dt_util.start_of_local_day() - SETTLE)
            data = {}
            for service_point, meter in self.meters.items():
                data[service_point] = await self._update_meter(service_point, meter)
        # Remember that the full history is in, so restarts don't import it again.
        if entry.data.get("history") != HISTORY_VERSION and self._history_done >= set(self.meters):
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, "history": HISTORY_VERSION})
        return data

    async def _find_meters(self) -> None:
        """Collect every electric smart meter on every account linked to this login.

        Gas meters and meters without AMI (smart meter) data are skipped: they have no real-time reads.
        """
        meters = {}  # built up first, so a failure halfway keeps the meters already known
        for link in await self.api.get_linked_accounts():
            account_id = link["billingAccountId"]
            account = await self.api.get_billing_account(account_id)
            for meter in account["meter"]["nodes"]:
                if meter.get("hasAmiSmartMeter") and "gas" not in str(meter.get("fuelType")).lower():
                    meters[str(meter["servicePointNumber"])] = MeterRecord(
                        **meter,
                        premise=str(account["premiseNumber"]),
                        account=account_id,
                        customer=str(account.get("customerNumber")),
                    )
        self.meters = meters

    def _remove_stale_devices(self) -> None:
        """Remove the devices of meters no longer on the login (their statistics stay in the database)."""
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.config_entry.entry_id):
            if not any(domain == DOMAIN and ident in self.meters for domain, ident in device.identifiers):
                registry.async_update_device(device.id, remove_config_entry_id=self.config_entry.entry_id)

    def _problem(self, service: str, message: str, err: BaseException) -> None:
        """Log a failing optional service: a warning the first time, then only at debug level until it recovers."""
        level = logging.DEBUG if service in self._failing else logging.WARNING
        self._failing.add(service)
        _LOGGER.log(level, "%s: %s", message, _describe(err))

    def _recovered(self, service: str, message: str) -> None:
        """Log once that a service which was failing works again."""
        if service in self._failing:
            self._failing.discard(service)
            _LOGGER.info(message)

    def _rewrite_from(self, service_point: str, since: datetime) -> None:
        """Schedule a meter's statistics to be rewritten from `since` onwards at its next update.

        If a rewrite is already scheduled, the earlier of the two start hours wins, so nothing scheduled is skipped.
        """
        since = _hour(since)
        self._rewrite[service_point] = min(self._rewrite.get(service_point, since), since)

    async def _update_rates(self) -> None:
        """Work out each account's cost per kWh from its bill history.

        Each bill's rate is its total charges divided by its kWh, so supply, delivery, taxes and fixed fees are
        all included. Hours not covered by a bill yet use the blended rate of the last three bills.
        """
        accounts = {(meter["account"], meter["customer"]) for meter in self.meters.values()}
        for account, customer in accounts:
            try:
                bills = await self.api.get_electric_bill_history(account, customer)
            except Exception as err:  # noqa: BLE001 - billing being down must never stop usage tracking
                self._problem("bills", "Could not fetch National Grid bill history", err)
                continue
            self._recovered("bills", "National Grid bill history is available again")
            usable = self._usable_bills(bills)
            if not usable:
                continue
            # Bills come newest first, so periods[0] is the newest bill period.
            periods = [(bill.start, bill.end, bill.charges / bill.kwh) for bill in usable]
            known_periods = self.rates.get(account, ([], 0.0))[0]
            if not known_periods or periods[0] != known_periods[0]:
                # A new bill (or the first look after a restart): reprice the newest bill period.
                for service_point, meter in self.meters.items():
                    if meter["account"] == account:
                        self._rewrite_from(service_point, periods[0][0])
            recent = usable[:3]
            recent_charges = sum(bill.charges for bill in recent)
            recent_kwh = sum(bill.kwh for bill in recent)
            self.rates[account] = (periods, round(recent_charges / recent_kwh, 4))
        self._rates_checked = dt_util.utcnow()

    @staticmethod
    def _usable_bills(bills: list[ElectricBillRecord]) -> list[Bill]:
        """The bills a rate can be worked out from, with their totals as floats: kWh must be a finite number above
        zero (a bill with no usage would divide by zero), and charges a finite number, zero or more."""
        usable = []
        for bill in bills:
            kwh, charges = _finite(bill.get("totalKwh")), _finite(bill.get("totalCharges"))
            if kwh is None or charges is None or kwh <= 0 or charges < 0:
                if kwh != 0:  # a bill with no usage is normal; anything else is worth a note
                    _LOGGER.debug("Skipped a National Grid bill whose kWh or charges aren't usable")
                continue
            usable.append(Bill(_local(bill["readFromDate"]), _local(bill["readDate"]), charges, kwh))
        return usable

    def rate(self, service_point: str, hour: datetime | None = None) -> float | None:
        """Return the $/kWh for an hour: its bill period's rate, or the blended rate (also when `hour` is None).

        Returns None until bill history has been fetched once, and for a meter no longer on the login.
        """
        meter = self.meters.get(service_point)
        if meter is None:
            return None
        if (account_rates := self.rates.get(meter["account"])) is None:
            return None
        periods, blended = account_rates
        if hour:
            for start, end, period_rate in periods:
                if start <= hour < end:
                    return period_rate
        return blended

    async def _recorder[Result](self, query: Callable[[], Result]) -> Result:
        """Run a recorder database query in the recorder's own thread, as Home Assistant requires."""
        return await get_instance(self.hass).async_add_executor_job(query)

    # --- one meter's update ------------------------------------------------------------------------------------
    # _update_meter runs the steps below in order. Each step is its own method so it can be read on its own.

    async def _update_meter(self, service_point: str, meter: MeterRecord) -> list[Read]:
        """Bring one meter's four statistics up to date and return its recent real-time reads (for the sensors)."""
        ids = {key: f"{DOMAIN}:{slugify(service_point)}_{key}" for key in STATISTICS}
        now = dt_util.utcnow()

        # 1. Where each statistic ends now.
        last = await self._last_stored(ids)
        next_new = last["energy"][0] + HOUR  # first hour not stored yet
        latest_totals = {key: total for key, (_, total) in last.items()}

        # 2. The first hour to write (earlier than next_new when stored hours are being rewritten).
        full, since = self._first_hour_to_write(service_point, meter, last, next_new, now)

        # 3. When rewriting, the hours already stored and the running totals just before `since`.
        stored: StoredHours = {}
        base = latest_totals
        if since < next_new:
            stored, base = await self._stored_hours(ids, last, since)

        # 4. Settled data (exact) for anything older than about a day.
        settled, settled_failed, full = await self._fetch_settled(service_point, meter, since, now, full)
        if settled_failed and not full:
            # Without settled data a rewrite would only repeat what's stored, so just add new hours this time.
            # The scheduled rewrite stays in place and runs once settled data is back.
            since, stored, base = next_new, {}, latest_totals

        # 5. Real-time 15-minute reads.
        reads, realtime, newest = await self._fetch_realtime(service_point, meter, since, now)

        # 6. The rows to write, hour by hour, with running totals.
        rows = self._build_rows(service_point, since, settled, realtime, stored, base, newest)
        if rows is None:
            return reads  # nothing at all to write yet

        # 7. Save, then clear what this update has done.
        self._save(service_point, ids, rows)
        if not settled_failed:
            self._rewrite.pop(service_point, None)
            if full:
                self._history_done.add(service_point)
        return reads

    async def _last_stored(self, ids: dict[str, str]) -> Last:
        """Step 1: for each statistic, (start of its last hour, running total), or (EPOCH, 0) when it's empty."""
        last: Last = {}
        for key, statistic_id in ids.items():
            last_rows = await self._recorder(partial(get_last_statistics, self.hass, 1, statistic_id, True, {"sum"}))
            if rows := last_rows.get(statistic_id):
                # The sum is never missing on these statistics (they're all written with has_sum); 0 just in case.
                last[key] = (dt_util.utc_from_timestamp(rows[0]["start"]), rows[0]["sum"] or 0.0)
            else:
                last[key] = (EPOCH, 0.0)
        return last

    def _first_hour_to_write(
        self, service_point: str, meter: MeterRecord, last: Last, next_new: datetime, now: datetime
    ) -> tuple[bool, datetime]:
        """Step 2: decide whether a full history import is due, and the first hour to write. Returns (full, since).

        Normally that's the next new hour. It's earlier when a full history import is due (everything), when a
        rewrite was scheduled (a new day or a new bill), or when hours were stored before any rate was known
        (they have energy but no cost yet).
        """
        full = self.config_entry.data.get("history") != HISTORY_VERSION and now >= self._settled_retry
        since = EPOCH if full else min(next_new, self._rewrite.get(service_point, now))

        last_priced_hour = last["cost"][0]
        has_unpriced_hours = last_priced_hour < last["energy"][0]
        if self.rates.get(meter["account"]) and has_unpriced_hours:
            first_unpriced = last_priced_hour + HOUR if last_priced_hour > EPOCH else EPOCH
            since = min(since, first_unpriced)
        return full, since

    async def _stored_hours(
        self, ids: dict[str, str], last: Last, since: datetime
    ) -> tuple[StoredHours, dict[str, float]]:
        """Step 3: load the stored hours from `since` on, and each statistic's running total just before `since`.

        Returns (stored, base). `stored` maps an hour's timestamp to (imported, exported) kWh; those hours are kept
        unless better data arrives. `base` holds the totals the rewritten rows carry on from. Loading starts 60
        days before `since` so there's an earlier row to take each total from.
        """
        rows = await self._recorder(
            lambda: statistics_during_period(
                self.hass,
                max(since - timedelta(days=60), EPOCH),
                None,
                set(ids.values()),
                "hour",
                None,
                {"state", "sum"},
            )
        )
        # State and sum are never missing on these statistics; 0 just in case, as for an hour with no data.
        stored: StoredHours = {}
        for row in rows.get(ids["energy"], []):
            stored[row["start"]] = (row["state"] or 0.0, 0.0)
        for row in rows.get(ids["return"], []):
            imported = stored.get(row["start"], (0.0, 0.0))[0]
            stored[row["start"]] = (imported, row["state"] or 0.0)

        base: dict[str, float] = {}
        for key, statistic_id in ids.items():
            last_start, last_total = last[key]
            # A statistic that ends before `since` carries on from its final total; otherwise it starts from zero
            # unless an earlier row is found just below.
            base[key] = last_total if last_start < since else 0.0
            totals_before = [
                row["sum"] or 0.0 for row in rows.get(statistic_id, []) if row["start"] < since.timestamp()
            ]
            if totals_before:
                base[key] = totals_before[-1]
        return stored, base

    async def _fetch_settled(
        self, service_point: str, meter: MeterRecord, since: datetime, now: datetime, full: bool
    ) -> tuple[Hours, bool, bool]:
        """Step 4: fetch National Grid's settled (exact) readings from `since`, when that's more than a day ago.

        Returns (settled, failed, full). `settled` maps each hour to (imported, exported) kWh. `full` comes back
        False when a history import got nothing, so the poll carries on with real-time data instead.
        """
        settled: Hours = {}
        failed = False
        if since >= now - timedelta(days=1) or now < self._settled_retry:
            return settled, failed, full  # nothing old enough to need it, or waiting before asking again
        try:
            usages = await self.api.get_ami_energy_usages(
                str(meter["meterNumber"]),
                meter["premise"],
                service_point,
                meter["meterPointNumber"],
                max(dt_util.as_local(since).date(), date(1970, 1, 1)),
                dt_util.now().date(),
                fuel_type=meter.get("fuelType"),
            )
            # Records can be hourly or 15-minute, and an hour can be partly import and partly export, so add each
            # hour up as net kWh first and split it into imported and exported at the end.
            net_by_hour: defaultdict[datetime, float] = defaultdict(float)
            unusable: set[datetime] = set()
            for usage in usages:
                if "T" not in str(usage["date"]):
                    continue  # a whole-day total (date only) can't be placed in an hour, so it's not used
                hour = _hour(usage["date"])
                if hour < since:
                    continue
                # Negative is fine (export); anything that isn't a finite number makes the whole hour unusable,
                # since settled hours are taken as exact. Real-time or stored data covers it instead.
                quantity = _finite(usage.get("quantity"))
                if quantity is None:
                    unusable.add(hour)
                else:
                    net_by_hour[hour] += quantity
            if unusable:
                _LOGGER.debug("Skipped %d settled hours with readings that aren't numbers", len(unusable))
            settled = {hour: _split(net) for hour, net in net_by_hour.items() if hour not in unusable}
            self._recovered("settled", "National Grid settled usage is available again")
        except NET_ERRORS as err:
            self._problem("settled", "National Grid settled usage unavailable, using real-time data", err)
            failed = True
            self._settled_retry = now + RETRY_AFTER_ERROR
        if full and not settled:
            # Nothing settled came back: keep going on real-time data, and retry the import later.
            full = False
            self._settled_retry = max(self._settled_retry, now + RETRY_AFTER_EMPTY)
        return settled, failed, full

    async def _fetch_realtime(
        self, service_point: str, meter: MeterRecord, since: datetime, now: datetime
    ) -> tuple[list[Read], dict[datetime, RealtimeHour], datetime]:
        """Step 5: fetch the real-time 15-minute reads and add them up per hour.

        Returns (reads, realtime, newest): the reads oldest first (the sensors use them), a dict of hour ->
        RealtimeHour, and when the newest read ended. Reads always start from yesterday's midnight at the latest,
        so the "today" sensors are complete, and never earlier than National Grid keeps them.
        """
        yesterday = dt_util.start_of_local_day() - timedelta(days=1)
        start = max(min(since, yesterday), now - REALTIME_DAYS)
        library_reads = await self.api.get_interval_reads(
            meter["premise"],
            service_point,
            dt_util.as_local(start).replace(tzinfo=None),  # the API wants local time
        )
        # A read whose value isn't a finite number is dropped (negative is fine: export), so neither the statistics
        # nor the sensors see it. Its hour then counts as incomplete, like a missing read.
        reads: list[Read] = []
        realtime: defaultdict[datetime, RealtimeHour] = defaultdict(RealtimeHour)
        for library_read in library_reads:
            if (value := _finite(library_read.get("value"))) is None:
                continue
            read_start, read_end = _local(library_read["startTime"]), _local(library_read["endTime"])
            if not timedelta(0) < read_end - read_start <= HOUR:
                # The library mis-dates the read that spans a daylight saving change; every read is 15 minutes.
                read_start = read_end - QUARTER
            reads.append(Read(start=read_start, end=read_end, value=value))
            realtime[_hour(read_start)].add(value, read_end - read_start)
        if len(reads) < len(library_reads):
            _LOGGER.debug("Skipped %d real-time reads that aren't numbers", len(library_reads) - len(reads))
        reads.sort(key=lambda read: read["start"])
        newest = reads[-1]["end"] if reads else now
        return reads, realtime, newest

    def _build_rows(
        self,
        service_point: str,
        since: datetime,
        settled: Hours,
        realtime: dict[datetime, RealtimeHour],
        stored: StoredHours,
        base: dict[str, float],
        newest: datetime,
    ) -> dict[str, list[StatisticData]] | None:
        """Step 6: walk the hours in order, choose the best data for each, and build the rows with running totals.

        Returns {statistic key: [StatisticData]}, or None when there's no data at all. For each hour, settled data
        wins; then a complete real-time hour; a recent hour still filling in ends the walk until the next poll;
        and an older hour with missing reads (a meter outage, say) uses what there is, or what was stored before,
        until the daily rewrite replaces it with settled data.
        """
        candidates = [hour.timestamp() for hour in settled]
        candidates += [hour.timestamp() for hour in realtime]
        candidates += list(stored)
        if not candidates:
            return None
        hour = max(since, dt_util.utc_from_timestamp(min(candidates)))
        last_hour = dt_util.utc_from_timestamp(max(candidates))
        rows: defaultdict[str, list[StatisticData]] = defaultdict(list)
        totals = dict(base)
        while hour <= last_hour:
            ts = hour.timestamp()
            still_filling = hour + HOUR + FILL_GRACE > newest
            if hour in settled:
                imported, exported = settled[hour]
            elif hour in realtime and realtime[hour].complete:
                imported, exported = realtime[hour].imported, realtime[hour].exported
            elif still_filling and (hour in realtime or ts not in stored):
                break  # a recent hour still filling in: stop here and try again next poll
            elif hour in realtime:
                imported, exported = realtime[hour].imported, realtime[hour].exported
            else:
                imported, exported = stored.get(ts, (0.0, 0.0))
            values = {"energy": imported, "return": exported}
            hour_rate = self.rate(service_point, hour)
            if hour_rate is not None:
                values["cost"] = imported * hour_rate
                values["compensation"] = exported * hour_rate  # export is credited at the same rate (net metering)
            for key, value in values.items():
                totals[key] += value
                rows[key].append(StatisticData(start=hour, state=value, sum=totals[key]))
            hour += HOUR
        return rows

    def _save(self, service_point: str, ids: dict[str, str], rows: dict[str, list[StatisticData]]) -> None:
        """Step 7: save the rows. Rows for hours already stored are replaced; the recorder writes in the background."""
        for key, statistic_rows in rows.items():
            money = key in ("cost", "compensation")
            metadata = StatisticMetaData(
                mean_type=StatisticMeanType.NONE,
                has_sum=True,
                source=DOMAIN,
                statistic_id=ids[key],
                name=f"National Grid {service_point} {STATISTICS[key]}",
                unit_class=None if money else EnergyConverter.UNIT_CLASS,
                unit_of_measurement=self.hass.config.currency if money else UnitOfEnergy.KILO_WATT_HOUR,
            )
            async_add_external_statistics(self.hass, metadata, statistic_rows)
