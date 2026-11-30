"""Shared fixtures: custom integrations on, the recorder running, the clock frozen in New York, a fake National
Grid in place of py-nationalgrid's client, and a config entry for one login."""

from unittest.mock import patch

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from custom_components.nationalgrid.const import DOMAIN

from .fake_national_grid import PASSWORD, FakeNationalGrid, local

USERNAME = "user@example.com"


@pytest.fixture(autouse=True)
async def _home_assistant(recorder_mock, enable_custom_integrations, hass: HomeAssistant, freezer):
    """Every test: the recorder (the integration writes statistics), custom integrations, New York time."""
    await hass.config.async_set_time_zone("America/New_York")
    hass.config.currency = "USD"
    freezer.move_to(local(2026, 11, 10, 12, 0))


@pytest.fixture
def national_grid():
    """The fake National Grid, standing in for py-nationalgrid's client everywhere the integration makes one."""
    fake = FakeNationalGrid()
    with (
        patch("custom_components.nationalgrid.coordinator.NationalGridClient", fake.client),
        patch("custom_components.nationalgrid.config_flow.NationalGridClient", fake.client),
    ):
        yield fake


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    """A config entry for one National Grid login, added to Home Assistant but not set up."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=USERNAME,
        unique_id=USERNAME,
        data={CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD},
    )
    entry.add_to_hass(hass)
    return entry


async def set_up(hass: HomeAssistant, entry: MockConfigEntry) -> bool:
    """Set the entry up the way Home Assistant does, and wait for its statistics to be written."""
    result = await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await async_wait_recording_done(hass)
    return result


@pytest.fixture
async def loaded_entry(hass: HomeAssistant, config_entry, national_grid) -> MockConfigEntry:
    """The entry, set up against a fake National Grid with history from a week ago."""
    national_grid.install = local(2026, 11, 3)
    assert await set_up(hass, config_entry)
    return config_entry
