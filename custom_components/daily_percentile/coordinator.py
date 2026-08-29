"""Works out which period to look at, fetches it, and reduces it to numbers."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import partial

from homeassistant.components.recorder import get_instance, history
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .calc import build_segments, coverage, parse_percentiles, weighted_percentile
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

_LOGGER = logging.getLogger(__name__)


def parse_time(raw: str) -> time:
    """Parse "01:00:00" or "01:00"."""
    parsed = dt_util.parse_time(raw)
    if parsed is None:
        raise ValueError(f"not a time: {raw}")
    return parsed


def local_at(day: date, at: time) -> datetime:
    """A wall-clock moment on a local calendar day.

    Wall clock rather than elapsed time, deliberately: "between 01:00 and 04:00"
    means those readings on the clock. On the two nights a year the clock jumps,
    the window is three hours on the clock and two or four in real time, which
    is what someone asking for 01:00-04:00 means.
    """
    return datetime.combine(day, at).replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)


@dataclass
class PeriodResult:
    """One evaluated period."""

    start: datetime
    end: datetime
    coverage_seconds: float = 0.0
    segments: int = 0
    values: dict[float, float | None] = field(default_factory=dict)
    unit: str | None = None
    enough_data: bool = False


class PercentileCalculator:
    """Holds the configuration, the schedule, and the last result."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry

        settings = {**entry.data, **entry.options}
        self.source: str = settings[CONF_SOURCE]
        self.start_time = parse_time(settings.get(CONF_START_TIME, DEFAULT_START_TIME))
        self.end_time = parse_time(settings.get(CONF_END_TIME, DEFAULT_END_TIME))
        self.percentiles = parse_percentiles(
            settings.get(CONF_PERCENTILES, DEFAULT_PERCENTILES)
        )
        self.min_minutes: float = float(
            settings.get(CONF_MIN_MINUTES, DEFAULT_MIN_MINUTES)
        )

        self.result: PeriodResult | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsub: CALLBACK_TYPE | None = None

    # -- the period ---------------------------------------------------------

    def period_ending_on(self, day: date) -> tuple[datetime, datetime]:
        """The window whose end falls on `day`."""
        end = local_at(day, self.end_time)
        if self.start_time < self.end_time:
            start = local_at(day, self.start_time)
        else:
            # Equal means a full day; later means the window crosses midnight.
            start = local_at(day - timedelta(days=1), self.start_time)
        return start, end

    @property
    def window_hours(self) -> float:
        """How long the window is, in hours."""
        start, end = self.period_ending_on(dt_util.now().date())
        return (end - start).total_seconds() / 3600

    @property
    def required_keep_days(self) -> int:
        """The least recorder retention this window can be computed from.

        The window is read after it closes, so the recorder must still hold its
        oldest moment: the window itself, plus a day of slack for the purge
        running on its own schedule and for a computation that starts late.

        This is the one dependency that can fail silently. Nothing breaks, no
        entity goes unavailable -- the percentiles simply start describing the
        surviving tail of each window instead of the window, and a shorter
        `purge_keep_days` is exactly the change someone makes when a database
        grows too large.
        """
        return math.ceil(self.window_hours / 24) + 1

    def last_completed_period(self, now: datetime | None = None) -> tuple[datetime, datetime]:
        """The most recent window that has already finished."""
        now = now or dt_util.now()
        start, end = self.period_ending_on(now.date())
        if end > now:
            start, end = self.period_ending_on(now.date() - timedelta(days=1))
        return start, end

    # -- running it ---------------------------------------------------------

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        """Register an entity to be told when a new result lands."""
        self._listeners.append(update)

        def remove() -> None:
            self._listeners.remove(update)

        return remove

    @callback
    def async_start(self) -> None:
        """Recompute at the end of every period, on the clock."""
        self._unsub = async_track_time_change(
            self.hass,
            self._handle_period_end,
            hour=self.end_time.hour,
            minute=self.end_time.minute,
            second=self.end_time.second,
        )

    @callback
    def async_stop(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    @callback
    def async_check_retention(self) -> None:
        """Raise a repair if the recorder no longer keeps the window.

        Checked rather than assumed: `purge_keep_days` defaults to 10, which is
        ample, but it is a global setting this integration does not own and
        cannot see change. A repair issue puts it in front of whoever shortened
        it, on the day they do, instead of leaving a series that quietly starts
        measuring less than it says.
        """
        issue_id = f"recorder_retention_{self.entry.entry_id}"
        keep_days = get_instance(self.hass).keep_days
        required = self.required_keep_days

        if keep_days >= required:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            _LOGGER.debug(
                "%s: recorder keeps %d days, this window needs %d",
                self.entry.title,
                keep_days,
                required,
            )
            return

        _LOGGER.warning(
            "%s: recorder purge_keep_days is %d, but a %.1f h window needs at "
            "least %d days of history. The percentiles will describe only the "
            "part of each window the recorder still holds",
            self.entry.title,
            keep_days,
            self.window_hours,
            required,
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="recorder_retention",
            translation_placeholders={
                "name": self.entry.title,
                "keep_days": str(keep_days),
                "required": str(required),
                "window_hours": f"{self.window_hours:.0f}",
            },
        )

    async def _handle_period_end(self, _now: datetime) -> None:
        # Re-checked every period, not only at setup: this is where a retention
        # that was shortened weeks ago first costs something.
        self.async_check_retention()
        await self.async_refresh()

    async def async_refresh(self) -> None:
        """Evaluate the last completed period and tell the entities."""
        start, end = self.last_completed_period()
        try:
            self.result = await self._async_evaluate(start, end)
        except Exception:  # noqa: BLE001 - a failed history read must not kill the entry
            _LOGGER.exception(
                "%s: could not evaluate %s .. %s", self.source, start, end
            )
            return
        for update in list(self._listeners):
            update()

    async def _async_evaluate(self, start: datetime, end: datetime) -> PeriodResult:
        states = await get_instance(self.hass).async_add_executor_job(
            partial(
                history.state_changes_during_period,
                self.hass,
                start,
                end,
                self.source,
                include_start_time_state=True,
                no_attributes=True,
            )
        )

        samples = [
            (state.last_changed.timestamp(), state.state)
            for state in states.get(self.source, [])
        ]
        samples.sort(key=lambda sample: sample[0])

        segments = build_segments(samples, start.timestamp(), end.timestamp())
        seconds = coverage(segments)

        result = PeriodResult(
            start=start,
            end=end,
            coverage_seconds=seconds,
            segments=len(segments),
            unit=self._source_unit(),
            enough_data=seconds >= self.min_minutes * 60,
        )
        if result.enough_data:
            result.values = {
                percentile: weighted_percentile(segments, percentile)
                for percentile in self.percentiles
            }
        else:
            result.values = {percentile: None for percentile in self.percentiles}
            _LOGGER.debug(
                "%s: %.1f min of data in %s .. %s, below the %.0f min floor",
                self.source,
                seconds / 60,
                start,
                end,
                self.min_minutes,
            )
        return result

    def _source_unit(self) -> str | None:
        state = self.hass.states.get(self.source)
        if state is None:
            return None
        return state.attributes.get("unit_of_measurement")
