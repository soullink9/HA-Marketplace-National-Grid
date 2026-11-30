"""translations/en.json and icons.json: complete, stable, and free of URLs (hassfest rejects them)."""

import json
from pathlib import Path
import re

from custom_components.nationalgrid import config_flow, sensor

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "nationalgrid"
STRINGS = json.loads((ROOT / "translations" / "en.json").read_text())
ICONS = json.loads((ROOT / "icons.json").read_text())
# The English names users see; changing one renames entities on every install.
NAMES = {
    "power": "Grid power",
    "energy_today": "Energy imported today",
    "cost_today": "Cost today",
    "rate": "Effective rate",
}
SENSORS = [sensor.GridPowerSensor, sensor.EnergyTodaySensor, sensor.CostTodaySensor, sensor.RateSensor]


def strings(value):
    """Every string in a nested translation dict."""
    if isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    else:
        yield value


def test_no_urls():
    """No translation string holds a URL; addresses come in through description_placeholders."""
    for text in strings(STRINGS):
        assert not re.search(r"https?://|www\.", text), text


def test_entity_names_and_icons():
    """Every sensor's name and icon resolve by its translation key, and the English names never change."""
    assert {cls.key for cls in SENSORS} == set(NAMES)
    for key, name in NAMES.items():
        assert STRINGS["entity"]["sensor"][key]["name"] == name
        assert ICONS["entity"]["sensor"][key]["default"].startswith("mdi:")


def test_every_field_is_described():
    """Every form field has a label and a data_description."""
    schemas = {
        "user": config_flow.USER_SCHEMA,
        "reauth_confirm": config_flow.PASSWORD_SCHEMA,
        "reconfigure": config_flow.PASSWORD_SCHEMA,
    }
    for step, schema in schemas.items():
        texts = STRINGS["config"]["step"][step]
        for field in schema.schema:
            assert str(field) in texts["data"], (step, field)
            assert str(field) in texts["data_description"], (step, field)


def test_errors_and_exceptions_have_text():
    """Every error key the flow can show, and every exception the coordinator raises, has text."""
    assert set(STRINGS["config"]["error"]) == {"invalid_auth", "cannot_connect", "unknown"}
    assert set(STRINGS["exceptions"]) == {"auth_failed", "cannot_connect"}
    source = (ROOT / "coordinator.py").read_text()
    for key in re.findall(r'translation_key="([a-z_]+)"', source):
        assert key in STRINGS["exceptions"], key
