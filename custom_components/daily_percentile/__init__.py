"""Daily percentile: time-weighted percentiles of a sensor over a daily window."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import PercentileCalculator

PLATFORMS = [Platform.SENSOR]

type PercentileConfigEntry = ConfigEntry[PercentileCalculator]


async def async_setup_entry(hass: HomeAssistant, entry: PercentileConfigEntry) -> bool:
    """Set up one configured window."""
    calculator = PercentileCalculator(hass, entry)
    entry.runtime_data = calculator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    calculator.async_start()
    entry.async_on_unload(calculator.async_stop)

    # The window is read out of the recorder after it closes, so the recorder
    # has to still hold it. Say so now rather than at the first short answer.
    calculator.async_check_retention()

    # Fill in the last completed period now, so a fresh install or a restart
    # does not wait until tomorrow to say anything.
    await calculator.async_refresh()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PercentileConfigEntry) -> bool:
    """Unload a window."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


__all__ = ["DOMAIN"]
