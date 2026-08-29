"""Config and options flow -- everything is editable in the UI."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .calc import parse_percentiles
from .const import (
    CONF_END_TIME,
    CONF_MIN_MINUTES,
    CONF_PERCENTILES,
    CONF_SOURCE,
    CONF_START_TIME,
    DEFAULT_END_TIME,
    DEFAULT_MIN_MINUTES,
    DEFAULT_PERCENTILES,
    DEFAULT_START_TIME,
    DOMAIN,
)
from .coordinator import parse_time


def _window_schema(defaults: dict[str, Any]) -> vol.Schema:
    """The half of the form that is editable after creation."""
    return vol.Schema(
        {
            vol.Required(
                CONF_START_TIME, default=defaults.get(CONF_START_TIME, DEFAULT_START_TIME)
            ): selector.TimeSelector(),
            vol.Required(
                CONF_END_TIME, default=defaults.get(CONF_END_TIME, DEFAULT_END_TIME)
            ): selector.TimeSelector(),
            vol.Required(
                CONF_PERCENTILES,
                default=defaults.get(CONF_PERCENTILES, DEFAULT_PERCENTILES),
            ): selector.TextSelector(),
            vol.Required(
                CONF_MIN_MINUTES,
                default=defaults.get(CONF_MIN_MINUTES, DEFAULT_MIN_MINUTES),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=1440,
                    step=1,
                    unit_of_measurement="min",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
        }
    )


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    """Check what the schema cannot."""
    errors: dict[str, str] = {}
    try:
        parse_percentiles(user_input[CONF_PERCENTILES])
    except ValueError:
        errors[CONF_PERCENTILES] = "invalid_percentiles"
    for field in (CONF_START_TIME, CONF_END_TIME):
        try:
            parse_time(user_input[field])
        except ValueError:
            errors[field] = "invalid_time"
    return errors


class DailyPercentileConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create one window."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(user_input)
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={
                        CONF_NAME: user_input[CONF_NAME],
                        CONF_SOURCE: user_input[CONF_SOURCE],
                        CONF_START_TIME: user_input[CONF_START_TIME],
                        CONF_END_TIME: user_input[CONF_END_TIME],
                        CONF_PERCENTILES: user_input[CONF_PERCENTILES],
                        CONF_MIN_MINUTES: user_input[CONF_MIN_MINUTES],
                    },
                )

        defaults = user_input or {}
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): (
                    selector.TextSelector()
                ),
                vol.Required(CONF_SOURCE, default=defaults.get(CONF_SOURCE)): (
                    selector.EntitySelector(
                        selector.EntitySelectorConfig(domain="sensor")
                    )
                ),
            }
        ).extend(_window_schema(defaults).schema)

        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: Any) -> OptionsFlow:
        return DailyPercentileOptionsFlow()


class DailyPercentileOptionsFlow(OptionsFlowWithReload):
    """Edit the window afterwards."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(user_input)
            if not errors:
                return self.async_create_entry(data=user_input)

        defaults = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_window_schema(defaults),
            errors=errors,
        )
