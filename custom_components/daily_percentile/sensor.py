"""One sensor per requested percentile."""

from __future__ import annotations

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import PercentileConfigEntry
from .calc import format_percentile
from .const import (
    ATTR_COVERAGE_MINUTES,
    ATTR_MINIMUM_MINUTES,
    ATTR_PERIOD_END,
    ATTR_PERIOD_START,
    ATTR_SEGMENTS,
    ATTR_SOURCE,
    DOMAIN,
)
from .coordinator import PercentileCalculator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PercentileConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create a sensor for each percentile in the entry."""
    calculator = entry.runtime_data
    async_add_entities(
        PercentileSensor(calculator, entry, percentile)
        for percentile in calculator.percentiles
    )


class PercentileSensor(RestoreSensor):
    """A percentile of the source sensor over the last completed window."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1

    def __init__(
        self,
        calculator: PercentileCalculator,
        entry: PercentileConfigEntry,
        percentile: float,
    ) -> None:
        self._calculator = calculator
        self._percentile = percentile
        self._attr_name = format_percentile(percentile)
        self._attr_unique_id = f"{entry.entry_id}_p{percentile:g}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="Daily percentile",
        )

    async def async_added_to_hass(self) -> None:
        """Restore the last value, then follow the calculator."""
        await super().async_added_to_hass()

        if (restored := await self.async_get_last_sensor_data()) is not None:
            self._attr_native_value = restored.native_value
            self._attr_native_unit_of_measurement = restored.native_unit_of_measurement

        self.async_on_remove(
            self._calculator.async_add_listener(self._handle_new_result)
        )
        self._handle_new_result(write=False)

    @callback
    def _handle_new_result(self, write: bool = True) -> None:
        result = self._calculator.result
        if result is None:
            return
        # `unknown` rather than a number the window did not earn: too little
        # measured time, or nothing to measure at all.
        self._attr_native_value = result.values.get(self._percentile)
        if result.unit is not None:
            self._attr_native_unit_of_measurement = result.unit
        if write:
            self.async_write_ha_state()

    async def async_update(self) -> None:
        """Recompute on demand (homeassistant.update_entity)."""
        await self._calculator.async_refresh()

    @property
    def available(self) -> bool:
        """Available even without a value -- `unknown` is the answer, not a fault."""
        return True

    @property
    def device_class(self) -> SensorDeviceClass | None:
        source = self.hass.states.get(self._calculator.source)
        if source is None:
            return None
        try:
            return SensorDeviceClass(source.attributes.get("device_class"))
        except ValueError:
            return None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        result = self._calculator.result
        attributes: dict[str, object] = {
            ATTR_SOURCE: self._calculator.source,
            ATTR_MINIMUM_MINUTES: self._calculator.min_minutes,
        }
        if result is not None:
            attributes[ATTR_PERIOD_START] = dt_util.as_local(result.start).isoformat()
            attributes[ATTR_PERIOD_END] = dt_util.as_local(result.end).isoformat()
            attributes[ATTR_COVERAGE_MINUTES] = round(result.coverage_seconds / 60, 1)
            attributes[ATTR_SEGMENTS] = result.segments
        return attributes
