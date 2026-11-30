"""The diagnostics download: useful contents, and nothing in TO_REDACT survives."""

import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.components.diagnostics import get_diagnostics_for_config_entry

from custom_components.nationalgrid.diagnostics import TO_REDACT

from .conftest import USERNAME
from .fake_national_grid import PASSWORD


async def test_diagnostics(hass: HomeAssistant, hass_client, loaded_entry):
    """The meters, rates and newest reads are there; credentials and every account number are not."""
    result = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)
    text = json.dumps(result)
    meter = result["meters"][0]
    assert meter["meter"]["fuelType"] == "Electric" and meter["reads"] > 0 and meter["newest_reads"]
    assert meter["blended_rate"] == 0.25 and len(meter["bill_periods"]) == 3
    for private in (USERNAME, PASSWORD, "123", "999", "55", "A1", "M1", "D1"):
        assert f'"{private}"' not in text and f": {private}," not in text, private

    def keys(value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield key, item
                yield from keys(item)
        elif isinstance(value, list):
            for item in value:
                yield from keys(item)

    for key, item in keys(result):
        if key in TO_REDACT:
            assert item == "**REDACTED**", key
