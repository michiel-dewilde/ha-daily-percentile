"""The arithmetic, with no Home Assistant imports.

Kept dependency-free on purpose: the same functions that run inside Home
Assistant run under `tests/test_calc.py` on a workstation, against hand-checked
cases. A percentile that is wrong is not visibly wrong.
"""

from __future__ import annotations

import math

# A state that is not a number carries no measurement. Its duration is not
# counted as coverage either -- that is the whole point of weighting by the time
# in which something was actually measured.
_NOT_A_VALUE = ("unknown", "unavailable", "none", "")


def as_float(raw: object) -> float | None:
    """Return `raw` as a finite float, or None if it is not a measurement."""
    if raw is None:
        return None
    if isinstance(raw, str) and raw.strip().lower() in _NOT_A_VALUE:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def build_segments(
    samples: list[tuple[float, object]], start: float, end: float
) -> list[tuple[float, float]]:
    """Turn recorded state changes into (value, seconds) pairs.

    `samples` is (timestamp, raw state) sorted ascending, where the first entry
    may predate `start` -- that is the state the entity was already in when the
    window opened, and it holds until the next change. Each state is clipped to
    the window, and non-numeric states are dropped, taking their duration with
    them.
    """
    segments: list[tuple[float, float]] = []
    for index, (timestamp, raw) in enumerate(samples):
        next_change = samples[index + 1][0] if index + 1 < len(samples) else end
        segment_start = max(timestamp, start)
        segment_end = min(next_change, end)
        if segment_end <= segment_start:
            continue
        value = as_float(raw)
        if value is None:
            continue
        segments.append((value, segment_end - segment_start))
    return segments


def coverage(segments: list[tuple[float, float]]) -> float:
    """Total seconds of the window that carry a measurement."""
    return sum(seconds for _, seconds in segments)


def weighted_percentile(
    segments: list[tuple[float, float]], percentile: float
) -> float | None:
    """Time-weighted percentile of (value, seconds) pairs.

    The lowest recorded value at or below which at least `percentile` % of the
    *measured time* lies. Each value counts for as long as it was held, so a rate
    that stood for ten minutes weighs thirty times one that stood for twenty
    seconds. That weighting is not a refinement, it is required: Home Assistant's
    recorder only writes a row when a value *changes*, so counting rows would
    make an hour of steady breathing weigh the same as a single reading.

    The result is always a value that was actually measured -- no interpolation.
    Interpolating between two neighbours is defensible when every value carries
    the same weight, and badly wrong when one does not: a rate held for three
    hours of a four-hour window is the median of that window, and an interpolated
    median would report something between it and the next value up, which was
    never true for a single second.
    """
    if not segments:
        return None
    total = coverage(segments)
    if total <= 0:
        return None

    target = max(0.0, min(1.0, percentile / 100.0)) * total

    cumulative = 0.0
    value = segments[0][0]
    for value, seconds in sorted(segments):
        cumulative += seconds
        # The tolerance absorbs the rounding of summing thousands of durations;
        # without it a p100 can fall past the last value.
        if cumulative >= target - 1e-9:
            return value
    return value


def parse_percentiles(raw: str) -> list[float]:
    """Parse "10, 50, 90" into [10.0, 50.0, 90.0].

    Raises ValueError on anything that is not a list of numbers in 0-100, so the
    config flow can say so rather than creating sensors that never report.
    """
    values: list[float] = []
    for chunk in str(raw).replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        value = float(chunk)
        if not 0.0 <= value <= 100.0:
            raise ValueError(f"percentile out of range: {value}")
        if value not in values:
            values.append(value)
    if not values:
        raise ValueError("no percentiles given")
    return values


def format_percentile(percentile: float) -> str:
    """Name a percentile for an entity: 50 -> "P50", 97.5 -> "P97.5"."""
    if float(percentile).is_integer():
        return f"P{int(percentile)}"
    return f"P{percentile:g}"
