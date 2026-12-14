"""The base every National Grid entity shares: its meter's device, its name and its availability.

One device per meter (a login can have several), named after the meter's service point number. National Grid is
a cloud service, so the device is a service device: there is nothing to reach on the local network.
"""

from typing import override

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, WEBSITE
from .coordinator import NationalGridCoordinator


class NationalGridEntity(CoordinatorEntity[NationalGridCoordinator]):
    """Shared base: attaches the entity to its meter's device and takes its name from translations/en.json."""

    _attr_has_entity_name = True
    key = ""  # set by each entity; part of the unique ID, and its name's and icon's key in translations/icons.json

    def __init__(self, coordinator: NationalGridCoordinator, service_point: str) -> None:
        """Attach the entity to its meter's device."""
        super().__init__(coordinator)
        self.service_point = service_point
        self._attr_unique_id = f"{service_point}_{self.key}"
        self._attr_translation_key = self.key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, service_point)},
            name=f"National Grid {service_point}",
            manufacturer="National Grid",
            model="Electric smart meter",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=WEBSITE,
        )

    @property
    @override
    def available(self) -> bool:
        """Unavailable only when the last update failed or the meter is no longer on the login."""
        return super().available and self.service_point in self.coordinator.meters

    @callback
    @override
    def async_entity_id_changed(self, old_entity_id: str) -> None:  # type: ignore[misc, unused-ignore]
        """Opt in to Home Assistant 2026.11's in-place entity ID change.

        When the user renames the entity ID, Home Assistant updates this entity where it stands instead of removing
        and re-adding it (mandatory from 2027.11). Nothing here is keyed on the entity ID, so there's nothing to
        move; Home Assistant writes the state under the new ID once this returns.

        The type-check ignores are there because the tests (and so mypy) still run on Home Assistant 2026.10, which
        doesn't have this hook yet; "unused-ignore" keeps them quiet on 2026.11 and later. Remove them once
        requirements_test.txt brings Home Assistant 2026.11 or newer.
        """
        super().async_entity_id_changed(old_entity_id)  # type: ignore[misc, unused-ignore]
