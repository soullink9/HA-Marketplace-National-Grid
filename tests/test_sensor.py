"""The four sensors of each meter: their states, units, names and icons, read the way Home Assistant shows them."""

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.nationalgrid.const import DOMAIN

PREFIX = "sensor.national_grid_123_"


async def test_states(hass: HomeAssistant, loaded_entry):
    """Values from the fake's reads and bills (noon on Nov 10: the last read ended 11:15, during solar export)."""
    power = hass.states.get(PREFIX + "grid_power")
    assert float(power.state) < 0  # exporting: negative
    assert power.attributes[ATTR_UNIT_OF_MEASUREMENT] == "kW"
    assert power.attributes["interval_end"].startswith("2026-11-10T11:15:00")
    today = hass.states.get(PREFIX + "energy_imported_today")
    assert float(today.state) > 0 and today.attributes[ATTR_UNIT_OF_MEASUREMENT] == "kWh"
    rate = hass.states.get(PREFIX + "effective_rate")
    assert float(rate.state) == 0.25  # (150 + 125 + 100) / 1500
    assert rate.attributes[ATTR_UNIT_OF_MEASUREMENT] == "USD/kWh"
    cost = hass.states.get(PREFIX + "cost_today")
    assert float(cost.state) == round(float(today.state) * 0.25, 2)
    assert cost.attributes[ATTR_UNIT_OF_MEASUREMENT] == "USD"


async def test_names_icons_and_unique_ids(hass: HomeAssistant, loaded_entry):
    """Names and icons come from translations and icons.json; unique IDs are "<service point>_<key>" forever."""
    registry = er.async_get(hass)
    expected = {
        "power": ("Grid power", "mdi:transmission-tower"),
        "energy_today": ("Energy imported today", "mdi:lightning-bolt"),
        "cost_today": ("Cost today", "mdi:cash"),
        "rate": ("Effective rate", "mdi:cash-clock"),
    }
    for key, (name, icon) in expected.items():
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"123_{key}")
        assert entity_id, key
        state = hass.states.get(entity_id)
        assert state.attributes["friendly_name"] == f"National Grid 123 {name}"
        assert (
            state.attributes.get("icon", icon) == icon
        )  # an icon by translation key reaches the frontend, not the state
        assert registry.async_get(entity_id).translation_key == key


async def test_renamed_entity_id_changes_in_place(hass: HomeAssistant, loaded_entry):
    """Renaming an entity ID keeps the entity and its state (Home Assistant 2026.11's in-place change)."""
    registry = er.async_get(hass)
    entity_id = PREFIX + "grid_power"
    value = hass.states.get(entity_id).state
    registry.async_update_entity(entity_id, new_entity_id="sensor.my_grid_power")
    await hass.async_block_till_done()
    assert hass.states.get(entity_id) is None
    assert hass.states.get("sensor.my_grid_power").state == value
