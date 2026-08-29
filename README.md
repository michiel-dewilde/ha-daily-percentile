# Daily percentile

Percentiles of a Home Assistant sensor over a window that repeats every day —
a whole calendar day, or a fixed stretch of the night — **weighted by how long
each value was held**, and recorded as long-term statistics.

Built for a breathing-rate sensor that reports for part of the day and
`unknown` for the rest, where "what was the median overnight" is the question
and a plain average of whatever happened to be recorded is not the answer.

## Why weight by time

Home Assistant's recorder writes a row when a value **changes**. A rate that
stood still for ten minutes leaves one row; a restless minute leaves three.
Count those rows and the restless minute outweighs the ten quiet ones.

So every recorded value counts for the seconds it was actually held. Non-numeric
states — `unknown`, `unavailable` — are not counted as low readings and their
duration is not counted at all. The percentile is over *the time in which the
source was measuring something*, which for a sensor that withholds a value when
it cannot measure is the only reading that means anything.

That also means the result answers a question about time:

> **P90 = 32 /min** — for 90 % of the measured time the rate was at or below 32.

## What it creates

One config entry describes one window. Each percentile in it becomes a sensor:

| | |
|---|---|
| state | the percentile over the **last completed** window |
| state class | `measurement`, so Home Assistant keeps long-term statistics of it |
| unit | copied from the source |
| when there is too little data | `unknown` — never a number the window did not earn |

Attributes carry `period_start`, `period_end`, `coverage_minutes` (how much of
the window actually held a measurement), `segments` and `minimum_minutes`.

The value is computed once, when the window closes — at midnight for a calendar
day, at 04:00 for a 01:00–04:00 night — and holds until the next one. A flat
step per day is what makes the statistics graph readable.

## The floor

`min_minutes` (default 15) is the least measured time a window must contain
before a number is published. Below it the sensors read `unknown`.

This is the setting that decides whether the series can be trusted. A percentile
over four minutes of data is arithmetic, not a measurement, and once it is in
long-term statistics nothing downstream can tell it apart from a good day.

## Installation

HACS → three dots → **Custom repositories** → add
`https://github.com/michiel-dewilde/ha-daily-percentile` as an **Integration**,
then download it and restart Home Assistant.

Then **Settings → Devices & services → Add integration → Daily percentile**.

## Configuring a window

| field | |
|---|---|
| **Name** | names the device the sensors are grouped under |
| **Source sensor** | any numeric sensor |
| **Window starts at** / **ends at** | local wall-clock times. Equal times mean a full calendar day |
| **Percentiles** | comma separated, one sensor each: `10, 50, 90` |
| **Minimum measured time** | the floor above |

Everything except the source is editable afterwards through **Configure**.

Two examples, which is what this was written for:

| | start | end | gives |
|---|---|---|---|
| whole calendar day | 00:00 | 00:00 | yesterday, midnight to midnight |
| the quiet part of the night | 01:00 | 04:00 | last night, three hours |

A window may cross midnight: `22:00` to `04:00` is the six hours ending at 04:00.

Times are wall clock, deliberately. On the two nights a year the clock jumps,
01:00–04:00 stays 01:00–04:00 on the clock and is two or four hours long in real
time — which is what someone asking for those hours means.

## What the percentile is, exactly

The lowest recorded value at or below which at least *p* % of the measured time
lies. No interpolation: the answer is always a value that was really measured.

Interpolating between neighbours is reasonable when every value carries the same
weight and wrong when one does not. If a rate held for three hours of a
four-hour window, it *is* the median of that window; an interpolated median
would report something between it and the next value up, which was never true
for a single second.

## Checking the arithmetic

`calc.py` imports nothing — no Home Assistant, no numpy. That is what lets the
same code that runs on the device run against hand-checked cases on a
workstation:

```sh
python tests/test_calc.py
```

The cases include the ones that are easy to get wrong: a value already held when
the window opened, a state that changed after it closed, `unknown` stretches,
and a lumpy weight distribution where the count-based answer and the time-based
answer differ.

## What the recorder has to keep

Each window is read out of the recorder **after it closes**, at full resolution —
every recorded state change, not the hourly long-term statistics, which cannot
carry a percentile. So the recorder has to still hold the window at that moment.

`purge_keep_days` defaults to **10** and a daily window needs **2**, so this is
normally free. It is checked anyway, at setup and again at the end of every
window, because it is the one dependency that fails *silently*: nothing breaks,
no entity goes unavailable, the percentiles simply start describing the
surviving tail of each window — and a shorter `purge_keep_days` is exactly the
change someone makes when a database grows too large. If retention is ever too
short for a configured window, a repair issue says so by name.

Required is the window rounded up to whole days, plus one for slack:

| window | needs |
|---|---|
| 01:00–04:00 | 2 days |
| a full calendar day | 2 days |

Once computed, the value no longer depends on the source history at all: it is a
`measurement` sensor of its own, and its long-term statistics outlive the states
it was derived from.

## Load

One history read per window per day, on the recorder's own executor. A day of a
sensor publishing every 20 seconds is a few thousand rows; the work is a sort.
Nothing is polled.

## Licence

MIT. See [LICENSE](LICENSE).
