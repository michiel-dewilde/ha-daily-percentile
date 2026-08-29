"""Hand-checked cases for the arithmetic. Run with `python tests/test_calc.py`.

No Home Assistant, no pytest: `calc.py` imports nothing, and that is what makes
the numbers checkable away from the device.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

# Loaded by path rather than as part of the package: importing the package would
# pull in `__init__.py`, and that one does need Home Assistant.
_spec = importlib.util.spec_from_file_location(
    "calc",
    Path(__file__).resolve().parents[1]
    / "custom_components"
    / "daily_percentile"
    / "calc.py",
)
calc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(calc)

as_float = calc.as_float
build_segments = calc.build_segments
coverage = calc.coverage
format_percentile = calc.format_percentile
parse_percentiles = calc.parse_percentiles
weighted_percentile = calc.weighted_percentile

FAILURES: list[str] = []


def check(name: str, got: object, want: object, tolerance: float = 1e-9) -> None:
    ok = (
        abs(got - want) <= tolerance
        if isinstance(got, float) and isinstance(want, float)
        else got == want
    )
    print(f"{'ok  ' if ok else 'FAIL'} {name}: got {got!r}, want {want!r}")
    if not ok:
        FAILURES.append(name)


# -- parsing -----------------------------------------------------------------

check("as_float number", as_float("27.5"), 27.5)
check("as_float unknown", as_float("unknown"), None)
check("as_float unavailable", as_float("unavailable"), None)
check("as_float text", as_float("low_snr"), None)
check("as_float nan", as_float("nan"), None)

check("parse percentiles", parse_percentiles("10, 50, 90"), [10.0, 50.0, 90.0])
check("parse dedupes", parse_percentiles("50,50"), [50.0])
try:
    parse_percentiles("101")
    check("parse rejects out of range", "no error", "ValueError")
except ValueError:
    check("parse rejects out of range", "ValueError", "ValueError")

check("format integer", format_percentile(50), "P50")
check("format fraction", format_percentile(97.5), "P97.5")


# -- segments ----------------------------------------------------------------

# A value already held when the window opens is clipped to the window, and the
# last one runs to the end of it.
samples = [(-100.0, "10"), (60.0, "20"), (180.0, "unknown"), (240.0, "30")]
segments = build_segments(samples, 0.0, 300.0)
check("clips the opening state", segments[0], (10.0, 60.0))
check("counts the middle state", segments[1], (20.0, 120.0))
check("drops the unknown", len(segments), 3)
check("runs to the window end", segments[2], (30.0, 60.0))
check("coverage excludes unknown", coverage(segments), 240.0)

# Nothing recorded at all.
check("empty window", build_segments([], 0.0, 300.0), [])
check("empty coverage", coverage([]), 0.0)

# A state that changed after the window closed does not count.
check("ignores states after the end", build_segments([(400.0, "5")], 0.0, 300.0), [])


# -- the percentile itself ---------------------------------------------------

check("no data", weighted_percentile([], 50), None)
check("single value", weighted_percentile([(27.0, 900.0)], 90), 27.0)

# Equal weights, four values: each holds a quarter of the time, so the answer
# steps at 25 %, 50 %, 75 % and 100 %.
equal = [(10.0, 60.0), (20.0, 60.0), (30.0, 60.0), (40.0, 60.0)]
check("equal weights, median", weighted_percentile(equal, 50), 20.0)
check("equal weights, below the first", weighted_percentile(equal, 5), 10.0)
check("equal weights, above the last", weighted_percentile(equal, 95), 40.0)
check("equal weights, p30", weighted_percentile(equal, 30), 20.0)
check("equal weights, p0", weighted_percentile(equal, 0), 10.0)
check("equal weights, p100", weighted_percentile(equal, 100), 40.0)

# Weighting is the point. One value held for an hour outweighs three held for a
# minute each, and the count-based median (25) is the wrong answer here.
weighted = [(10.0, 60.0), (20.0, 60.0), (30.0, 60.0), (40.0, 3600.0)]
check("weight decides the median", weighted_percentile(weighted, 50), 40.0)
check("light tail still reachable", weighted_percentile(weighted, 1), 10.0)

# Order of input must not matter.
check(
    "order independent",
    weighted_percentile(list(reversed(weighted)), 50),
    weighted_percentile(weighted, 50),
)

# A realistic shape: a night mostly at 27, with a restless spell at 40. The
# spell is 5.3 % of the measured time, so it belongs above P90 and not below it
# -- which is exactly the property that makes P90 worth recording separately.
night = [(27.0, 3 * 3600.0), (40.0, 600.0)]
check("p10 sits in the quiet part", weighted_percentile(night, 10), 27.0)
check("p50 sits in the quiet part", weighted_percentile(night, 50), 27.0)
check("p90 too, at 5.3 % restless", weighted_percentile(night, 90), 27.0)
check("p99 catches the restless spell", weighted_percentile(night, 99), 40.0)

# Zero-length segments cannot make it in, but must not break it if they do.
check("zero weight tolerated", weighted_percentile([(5.0, 0.0), (7.0, 10.0)], 50), 7.0)


print()
if FAILURES:
    print(f"{len(FAILURES)} failed: {', '.join(FAILURES)}")
    sys.exit(1)
print("all passed")
