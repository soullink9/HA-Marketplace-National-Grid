"""Setting up and unloading a login, what happens when National Grid can't be reached or refuses the password,
and meters that appear on or disappear from the login later."""

import copy
from datetime import timedelta

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from py_nationalgrid import CannotConnectError, InvalidAuthError
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.nationalgrid.const import DOMAIN, HISTORY_VERSION

from .conftest import set_up


async def test_setup_and_unload(hass: HomeAssistant, loaded_entry):
    """A login sets up its electric meter (not the gas one), and unloads cleanly."""
    assert loaded_entry.state is ConfigEntryState.LOADED
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), loaded_entry.entry_id)
    assert [device.identifiers for device in devices] == [{(DOMAIN, "123")}]
    assert devices[0].entry_type is dr.DeviceEntryType.SERVICE
    assert loaded_entry.data["history"] == HISTORY_VERSION  # the history import finished
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    assert loaded_entry.state is ConfigEntryState.NOT_LOADED


async def test_cannot_connect_retries_setup(hass: HomeAssistant, config_entry, national_grid):
    """National Grid unreachable at the start: Home Assistant retries the setup later."""
    national_grid.errors["get_linked_accounts"] = CannotConnectError("down")
    await set_up(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_rejected_password_starts_reauth(hass: HomeAssistant, config_entry, national_grid):
    """National Grid refuses the password: setup stops and Home Assistant asks for the new one."""
    national_grid.errors["get_linked_accounts"] = InvalidAuthError("no")
    await set_up(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == [SOURCE_REAUTH]


async def test_failed_update_marks_entities_unavailable(hass: HomeAssistant, freezer, loaded_entry, national_grid):
    """A failed poll makes the sensors unavailable; the next good one brings them back."""
    national_grid.errors["get_interval_reads"] = CannotConnectError("down")
    freezer.tick(timedelta(minutes=15))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.national_grid_123_grid_power").state == "unavailable"
    del national_grid.errors["get_interval_reads"]
    freezer.tick(timedelta(minutes=15))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("sensor.national_grid_123_grid_power").state != "unavailable"


async def next_day(hass: HomeAssistant, freezer):
    """Poll into the next day, when the integration looks for new and removed meters."""
    freezer.move_to(dt_util.start_of_local_day() + timedelta(days=1, minutes=15))
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=1))
    await hass.async_block_till_done(wait_background_tasks=True)
    await async_wait_recording_done(hass)


async def test_meters_added_and_removed_later(hass: HomeAssistant, freezer, loaded_entry, national_grid):
    """A meter added to the login gets its device and sensors without a reload; a removed meter's device goes."""
    account = national_grid.billing_accounts["A1"]
    new_meter = copy.deepcopy(account["meter"]["nodes"][0]) | {"servicePointNumber": 789, "meterNumber": "M3"}
    account["meter"]["nodes"].append(new_meter)
    await next_day(hass, freezer)
    assert hass.states.get("sensor.national_grid_789_grid_power") is not None
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "789_power")

    account["meter"]["nodes"] = [new_meter]  # meter 123 leaves the login
    await next_day(hass, freezer)
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), loaded_entry.entry_id)
    assert [device.identifiers for device in devices] == [{(DOMAIN, "789")}]


async def test_remove_device(hass: HomeAssistant, hass_ws_client, loaded_entry):
    """The user may delete a device only for a meter that's no longer on the login."""
    assert await async_setup_component(hass, "config", {})
    registry = dr.async_get(hass)
    (current,) = dr.async_entries_for_config_entry(registry, loaded_entry.entry_id)
    stale = registry.async_get_or_create(config_entry_id=loaded_entry.entry_id, identifiers={(DOMAIN, "000")})
    client = await hass_ws_client(hass)
    for device, allowed in ((current, False), (stale, True)):
        await client.send_json_auto_id(
            {
                "type": "config/device_registry/remove_config_entry",
                "config_entry_id": loaded_entry.entry_id,
                "device_id": device.id,
            }
        )
        response = await client.receive_json()
        assert response["success"] is allowed
