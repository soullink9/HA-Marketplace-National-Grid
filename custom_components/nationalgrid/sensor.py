"""Sensors for each National Grid meter: grid power, energy and cost so far today, and the effective rate.

These are for dashboards and automations. The Energy dashboard uses the long-term statistics written by
coordinator.py instead (National Grid's data arrives late, and statistics put each hour in the right place).

Unique IDs are "<service point>_<key>": changing a key would create new entities and orphan the old ones.
"""

from typing import Any, override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import NationalGridConfigEntry, Read
from .entity import NationalGridEntity

# The coordinator fetches everything; the sensors only read what it has, so they never need to wait on each other.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: NationalGridConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Create the four sensors for every meter, and for any meter added to the login later."""
    coordinator = entry.runtime_data
    added: set[str] = set()

    @callback
    def add_new_meters() -> None:
        """Add sensors for meters that have none yet (the coordinator looks for new meters once a day)."""
        sensors: list[NationalGridSensor] = []
        for service_point in coordinator.meters:
            if service_point in added:
                continue
            added.add(service_point)
            for sensor_class in (GridPowerSensor, EnergyTodaySensor, CostTodaySensor, RateSensor):
                sensors.append(sensor_class(coordinator, service_point))
        if sensors:
            async_add_entities(sensors)

    add_new_meters()
    entry.async_on_unload(coordinator.async_add_listener(add_new_meters))


class NationalGridSensor(NationalGridEntity, SensorEntity):
    """Shared base for the sensors: access to the meter's real-time reads."""

    @property
    def reads(self) -> list[Read]:
        """This meter's real-time 15-minute reads from the last update, oldest first."""
        return self.coordinator.data.get(self.service_point) or []

    def kwh_imported_today(self) -> float:
        """Energy taken from the grid since local midnight (exported intervals count as zero)."""
        midnight = dt_util.start_of_local_day()
        return sum(max(read["value"], 0) for read in self.reads if read["start"] >= midnight)


class GridPowerSensor(NationalGridSensor):
    """Average power over the latest 15-minute interval: positive when importing, negative when exporting.

    That sign convention is what the Energy dashboard's "Standard" power measurement type expects.
    """

    key = "power"
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT

    @property
    @override
    def native_value(self) -> float | None:
        """Convert the latest interval's kWh into average kW."""
        if not self.reads:
            return None
        latest = self.reads[-1]
        hours = (latest["end"] - latest["start"]).total_seconds() / 3600
        return round(latest["value"] / hours, 3)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """When the latest interval ended, so it's clear how fresh the value is."""
        if self.reads:
            return {"interval_end": self.reads[-1]["end"].isoformat()}
        return None


class EnergyTodaySensor(NationalGridSensor):
    """Energy imported from the grid today, from real-time reads. Resets at midnight."""

    key = "energy_today"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    @property
    @override
    def native_value(self) -> float | None:
        """Today's imported kWh."""
        return round(self.kwh_imported_today(), 3)


class CostTodaySensor(NationalGridSensor):
    """Approximate cost of today's imported energy, at the effective rate. Unknown until bills are fetched."""

    key = "cost_today"
    _attr_device_class = SensorDeviceClass.MONETARY

    @property
    @override
    def native_unit_of_measurement(self) -> str:
        """Home Assistant's configured currency."""
        return self.hass.config.currency

    @property
    @override
    def native_value(self) -> float | None:
        """Today's imported kWh times the effective rate."""
        if (rate := self.coordinator.rate(self.service_point)) is not None:
            return round(self.kwh_imported_today() * rate, 2)
        return None


class RateSensor(NationalGridSensor):
    """All-in cost per kWh, blended over the last three bills (total charges ÷ kWh)."""

    key = "rate"
    _attr_suggested_display_precision = 4

    @property
    @override
    def native_unit_of_measurement(self) -> str:
        """Currency per kWh, for example USD/kWh."""
        return f"{self.hass.config.currency}/{UnitOfEnergy.KILO_WATT_HOUR}"

    @property
    @override
    def native_value(self) -> float | None:
        """The blended rate, or None until bills are fetched."""
        return self.coordinator.rate(self.service_point)
