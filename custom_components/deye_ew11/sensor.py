"""Sensor platform with calculated sensors."""
from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_BATTERY_CAPACITY, DEFAULT_BATTERY_CAPACITY, DOMAIN
from .coordinator import DeyeCoordinator
from .runtime import battery_runtime, format_hours, running_since

_LOGGER = logging.getLogger(__name__)

def _runtime_estimate(data, capacity):
    """(mode, hours) for the Battery Runtime sensor, see runtime.battery_runtime."""
    return battery_runtime(data.get("battery_soc"), data.get("battery_power"), data.get("load_power"), capacity)


def _gen_running(data):
    return (data.get("gen_power") or 0) > 50


def _runtime_text(data, capacity):
    est = _runtime_estimate(data, capacity)
    return format_hours(est[1]) if est else None


# Definition of all sensors
SENSOR_TYPES = [
    # Connection
    ("Connection Status", "connection", None, None, None, "mdi:connection", lambda d, c: "Connected" if d.get("connected") else "Disconnected"),
    
    # Battery
    ("Battery SOC", "battery_soc", PERCENTAGE, SensorDeviceClass.BATTERY, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("battery_soc")),
    ("Battery Power", "battery_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("battery_power")),
    ("Battery Voltage", "battery_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("battery_voltage")),
    ("Battery Current", "battery_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("battery_current")),
    ("Battery Temp", "battery_temp", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("battery_temp")),
    
    # Temperatures
    ("DC Temperature", "dc_temp", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("dc_temp")),
    ("AC Temperature", "ac_temp", UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("ac_temp")),
    
    # Grid
    ("Grid Voltage", "grid_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("grid_voltage")),
    ("Grid Frequency", "grid_freq", UnitOfFrequency.HERTZ, SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("grid_freq")),
    ("Load Frequency", "load_freq", UnitOfFrequency.HERTZ, SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("load_freq")),
    ("Grid Power", "grid_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("grid_power")),
    ("Inverter Current", "inverter_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("inverter_current")),
    ("Grid Current", "grid_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("grid_current")),
    ("Load Current", "load_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("load_current")),
    
    # Load
    ("Load Power", "load_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("load_power")),
    
    # Generator
    ("Generator Power", "gen_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, "mdi:engine", lambda d, c: d.get("gen_power", 0)),
    ("Generator Status", "gen_status", None, None, None, "mdi:engine-outline", lambda d, c: "Running" if _gen_running(d) else "Stopped"),
    
    # PV
    ("PV Power", "pv_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, "mdi:solar-power", lambda d, c: d.get("pv_power")),
    ("PV1 Power", "pv1_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("pv1_power")),
    ("PV2 Power", "pv2_power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("pv2_power")),
    ("PV1 Voltage", "pv1_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("pv1_voltage")),
    ("PV1 Current", "pv1_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("pv1_current")),
    ("PV2 Voltage", "pv2_voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("pv2_voltage")),
    ("PV2 Current", "pv2_current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT, None, lambda d, c: d.get("pv2_current")),
    
    # Daily Energy
    ("Day Battery Charge", "day_battery_charge", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None, lambda d, c: d.get("day_battery_charge")),
    ("Day Battery Discharge", "day_battery_discharge", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None, lambda d, c: d.get("day_battery_discharge")),
    ("Day Grid Import", "day_grid_import", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None, lambda d, c: d.get("day_grid_import")),
    ("Day Grid Export", "day_grid_export", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None, lambda d, c: d.get("day_grid_export")),
    ("Day Load Energy", "day_load_energy", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None, lambda d, c: d.get("day_load_energy")),
    ("Day PV Energy", "day_pv_energy", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING, None, lambda d, c: d.get("day_pv_energy")),
    
    # Calculated sensors (NEW)
    ("Battery Capacity", "battery_capacity", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, None, "mdi:battery-sync", lambda d, c: c),
    ("Battery Remaining", "battery_remaining", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, None, "mdi:battery-charging", 
     lambda d, c: round((c * d.get("battery_soc", 0) / 100), 2) if c > 0 and d.get("battery_soc", 0) > 0 else 0),
    ("Battery Runtime", "battery_runtime", None, None, None, "mdi:clock-outline", _runtime_text),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensor platform."""
    coordinator: DeyeCoordinator = hass.data[DOMAIN][entry.entry_id]
    battery_capacity = entry.data.get(CONF_BATTERY_CAPACITY, DEFAULT_BATTERY_CAPACITY)
    
    sensors = [
        (DeyeGeneratorStatusSensor if key == "gen_status" else DeyeSensor)(
            coordinator, name, key, unit, device_class, state_class, icon, value_fn, battery_capacity
        )
        for name, key, unit, device_class, state_class, icon, value_fn in SENSOR_TYPES
    ]
    
    async_add_entities(sensors, True)
    _LOGGER.info("Added %d Deye sensors (battery capacity: %.2f kWh)", len(sensors), battery_capacity)


class DeyeSensor(CoordinatorEntity[DeyeCoordinator], SensorEntity):
    """Deye sensor entity."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DeyeCoordinator,
        name: str,
        key: str,
        unit: str | None,
        device_class: SensorDeviceClass | None,
        state_class: SensorStateClass | None,
        icon: str | None,
        value_fn,
        battery_capacity: float,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._attr_name = name
        self._attr_unique_id = f"{coordinator.entry.entry_id}_{key}"
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        if icon:
            self._attr_icon = icon
        self._key = key
        self._value_fn = value_fn
        self._battery_capacity = battery_capacity

    @property
    def native_value(self):
        """Return the state."""
        if not self.coordinator.data:
            return None
        return self._value_fn(self.coordinator.data, self._battery_capacity)

    @property
    def extra_state_attributes(self):
        """Battery Runtime: what the text means (charge/discharge/reserve) and the raw hours."""
        if self._key != "battery_runtime" or not self.coordinator.data:
            return None
        est = _runtime_estimate(self.coordinator.data, self._battery_capacity)
        return {"mode": est[0], "hours": round(est[1], 2)} if est else {"mode": None, "hours": None}

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success and self.coordinator.data is not None

    @property
    def device_info(self):
        """Return device info."""
        return self.coordinator.device_info


class DeyeGeneratorStatusSensor(DeyeSensor, RestoreEntity):
    """Generator Status with the start time of the current run (attribute running_since).

    The start time is restored after a Home Assistant restart, so the card keeps counting
    the same run instead of starting from zero.
    """

    _since = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state == "Running" and last.attributes.get("running_since"):
            self._since = dt_util.parse_datetime(last.attributes["running_since"])

    @callback
    def _handle_coordinator_update(self) -> None:
        data = self.coordinator.data or {}
        self._since = running_since(self._since, _gen_running(data), bool(data.get("connected")), dt_util.utcnow())
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self):
        return {"running_since": self._since.isoformat() if self._since else None}
