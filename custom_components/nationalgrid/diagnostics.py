"""The diagnostics download (the integration's page → ⋮ → Download diagnostics), for bug reports.

It holds what's needed to understand a problem: the config entry, the meters National Grid reported (its raw meter
records), the bill rates in use and the newest real-time reads. Every credential and every account, premise,
customer, meter and service point number is redacted, wherever it appears, so the file is safe to attach to a
public issue. The meters are listed rather than keyed by service point for the same reason.
"""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import NationalGridConfigEntry

# Every key that can hold a credential, an account number or an address, in the entry and in National Grid's data.
TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    "unique_id",
    "title",
    "account",
    "billingAccountId",
    "customer",
    "customerNumber",
    "premise",
    "premiseNumber",
    "servicePointNumber",
    "meterNumber",
    "meterPointNumber",
    "deviceCode",
    "serviceAddress",
    "serviceAddressCompressed",
}
NEWEST_READS = 8  # two hours of real-time reads are enough to see what's arriving, and how late


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: NationalGridConfigEntry) -> dict[str, Any]:
    """Return the entry, the meters, the rates and the newest reads, with every private value redacted."""
    coordinator = entry.runtime_data
    meters = []
    for service_point, meter in coordinator.meters.items():
        reads = (coordinator.data or {}).get(service_point) or []
        account_rates = coordinator.rates.get(meter["account"])
        meters.append(
            {
                "meter": meter,
                "reads": len(reads),
                "newest_reads": [
                    {"start": read["start"].isoformat(), "end": read["end"].isoformat(), "value": read["value"]}
                    for read in reads[-NEWEST_READS:]
                ],
                "bill_periods": [
                    {"start": start.isoformat(), "end": end.isoformat(), "rate": rate}
                    for start, end, rate in (account_rates[0] if account_rates else [])
                ],
                "blended_rate": account_rates[1] if account_rates else None,
            }
        )
    return async_redact_data(
        {
            "entry": {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "version": f"{entry.version}.{entry.minor_version}",
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            "last_update_success": coordinator.last_update_success,
            "meters": meters,
        },
        TO_REDACT,
    )
