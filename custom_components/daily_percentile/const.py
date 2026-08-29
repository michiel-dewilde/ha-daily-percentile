"""Constants."""

from __future__ import annotations

DOMAIN = "daily_percentile"

CONF_SOURCE = "source"
CONF_START_TIME = "start_time"
CONF_END_TIME = "end_time"
CONF_PERCENTILES = "percentiles"
CONF_MIN_MINUTES = "min_minutes"

DEFAULT_START_TIME = "00:00:00"
DEFAULT_END_TIME = "00:00:00"
DEFAULT_PERCENTILES = "10, 50, 90"
DEFAULT_MIN_MINUTES = 15

ATTR_SOURCE = "source"
ATTR_PERIOD_START = "period_start"
ATTR_PERIOD_END = "period_end"
ATTR_COVERAGE_MINUTES = "coverage_minutes"
ATTR_MINIMUM_MINUTES = "minimum_minutes"
ATTR_SEGMENTS = "segments"
