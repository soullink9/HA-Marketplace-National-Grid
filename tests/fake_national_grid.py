"""A fake National Grid, answering like py-nationalgrid's client, for the tests.

It works out every value from `usage()` (the true net kWh of each 15 minutes) and the frozen clock, with National
Grid's delays: settled readings arrive a day and a half late, real-time reads 45 minutes late and a little low.
Tests change its attributes (or subclass it) to add outages, bad data and new bills. Nothing here touches the
network: the tests patch NationalGridClient to return this object.
"""

from datetime import UTC, datetime, time, timedelta
import json
from pathlib import Path

from homeassistant.util import dt as dt_util
from py_nationalgrid import InvalidAuthError

FIXTURES = Path(__file__).parent / "fixtures"
TZ = dt_util.get_time_zone("America/New_York")
QUARTER = timedelta(minutes=15)
PASSWORD = "secret"


def load_fixture(name):
    """A recorded (or hand-written) National Grid reply from tests/fixtures/."""
    return json.loads((FIXTURES / name).read_text())


def local(*args):
    """Local wall-clock time in the tests' time zone (America/New_York) -> UTC instant."""
    return datetime(*args, tzinfo=TZ).astimezone(UTC)


def usage(start):
    """True net kWh for the 15 minutes starting at `start`: solar export from 10:00 to 15:00, import otherwise."""
    k = int(start.timestamp() // 900)
    if 10 <= start.astimezone(TZ).hour < 15:
        return round(-0.4 - 0.05 * (k % 2), 4)
    return round(0.2 + 0.1 * (k % 3), 4)


def library_read(start, value):
    """Shape a read exactly like py_nationalgrid's get_interval_reads (including its daylight saving quirk).

    The library takes the end time (with its UTC offset) from the API, then builds the start from the API's
    clock time on the same date and offset, so the read spanning the clock change comes out mis-dated.
    """
    end = datetime.fromisoformat((start + QUARTER).astimezone(TZ).isoformat())  # fixed offset, as parsed
    begin = datetime.combine(end.date(), time.fromisoformat(start.astimezone(TZ).strftime("%H:%M")), end.tzinfo)
    if begin > end:
        begin -= timedelta(days=1)
    return {"startTime": begin.isoformat(), "endTime": end.isoformat(), "value": value}


class FakeNationalGrid:
    """Answers like py_nationalgrid's NationalGridClient."""

    settled_lag = timedelta(hours=36)
    realtime_lag = timedelta(minutes=45)
    realtime_error = 0.97  # real-time reads are provisional: a little low

    def __init__(self):
        """One login with one account: an electric smart meter (123) and a gas meter (456, to be skipped)."""
        self.install = local(2026, 9, 1)  # settled data goes back to here
        self.password = PASSWORD
        self.accounts = [{"billingAccountId": "A1"}]
        self.billing_accounts = {"A1": load_fixture("billing_account.json")}
        self.bills = load_fixture("bills.json")  # newest first, like National Grid
        self.errors = {}  # method name -> exception it raises instead of answering
        self.calls = []
        self.config = None

    def client(self, config, session=None):
        """Stands in for NationalGridClient(config, session=...): remembers the sign-in, returns this fake."""
        self.config = config
        return self

    def now(self):
        """The frozen clock."""
        return dt_util.utcnow()

    def _answer(self, method):
        """Count the call, check the password, and raise the error a test set for this method, if any."""
        self.calls.append(method)
        if self.config is not None and self.config.password != self.password:
            raise InvalidAuthError("wrong password")
        if method in self.errors:
            raise self.errors[method]

    def realtime_value(self, start):
        """The provisional value the real-time feed gives for a slot (None: missing from the feed)."""
        return round(usage(start) * self.realtime_error, 5)

    def settled_value(self, start):
        """The exact value the settled feed gives for a slot."""
        return usage(start)

    async def get_linked_accounts(self):
        """The accounts linked to the login."""
        self._answer("get_linked_accounts")
        return self.accounts

    async def get_billing_account(self, account_id):
        """An account's premise, customer number and meters."""
        self._answer("get_billing_account")
        return self.billing_accounts[account_id]

    async def get_electric_bill_history(self, account, customer):
        """The account's bills, newest first."""
        self._answer("get_electric_bill_history")
        return self.bills

    async def get_ami_energy_usages(self, meter, premise, sp, meter_point, date_from, date_to, fuel_type=None):
        """Settled 15-minute records in UTC, as National Grid sends them, up to a day and a half ago."""
        self._answer("get_ami_energy_usages")
        t = max(self.install, local(date_from.year, date_from.month, date_from.day))
        stop = min(self.now() - self.settled_lag, local(date_to.year, date_to.month, date_to.day) + timedelta(days=1))
        records = []
        while t + QUARTER <= stop:
            records.append(
                {
                    "date": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                    "fuelType": "ELECTRIC",
                    "quantity": self.settled_value(t),
                }
            )
            t += QUARTER
        return records

    async def get_interval_reads(self, premise, sp, start_local_naive):
        """Real-time reads from the given local time, kept for a week, published 45 minutes late."""
        self._answer("get_interval_reads")
        t = max(start_local_naive.replace(tzinfo=TZ).astimezone(UTC), self.now() - timedelta(days=7))
        t = datetime.fromtimestamp(t.timestamp() // 900 * 900, UTC)
        reads = []
        while t + QUARTER <= self.now() - self.realtime_lag:
            value = self.realtime_value(t)
            if value is not None:
                reads.append(library_read(t, value))
            t += QUARTER
        return reads
