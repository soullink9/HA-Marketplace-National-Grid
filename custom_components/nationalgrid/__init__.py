"""National Grid (US) electric usage and cost for Home Assistant.

Home Assistant calls the functions here when the integration is added, reloaded or removed, and when the user
deletes one of its devices. The rest of the integration:

    const.py         the domain, the statistic keys, and every timing (poll, settle window, retries)
    coordinator.py   everything that talks to National Grid and writes the Energy dashboard statistics
    entity.py        the base entity: the meter's device, naming and availability
    sensor.py        the four sensors per meter
    config_flow.py   the sign-in form, re-authentication and reconfiguration
    diagnostics.py   the diagnostics download, with every credential and account number redacted
"""

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import DOMAIN
from .coordinator import NationalGridConfigEntry, NationalGridCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: NationalGridConfigEntry) -> bool:
    """Sign in, find the meters, run the first update (which imports history on a new install), add the sensors."""
    # The coordinator's web session is let go by Home Assistant itself when the entry is unloaded.
    coordinator = NationalGridCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NationalGridConfigEntry) -> bool:
    """Remove the sensors. Statistics stay in the database so the Energy dashboard keeps its history."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: NationalGridConfigEntry, device: DeviceEntry
) -> bool:
    """Let the user delete a meter's device only when that meter is no longer on the login.

    A current meter would come straight back at the next update, so deleting it is refused.
    """
    meters = entry.runtime_data.meters
    return not any(domain == DOMAIN and ident in meters for domain, ident in device.identifiers)
