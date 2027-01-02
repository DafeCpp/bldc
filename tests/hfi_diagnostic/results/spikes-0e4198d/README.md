# Passive HW410 ADC excursions

Build 0e4198d, 3S supply, motor and receiver disconnected. The logger
runs only during the passive calibration interval [2,3) s relative to
the first initialized ADC callback. It observes 12500 paired samples,
even if calibration stops early. Neither offsets nor guards are changed.

Run `python3 tests/hfi_diagnostic/bench_spikes.py boot1.json` from the
firmware root at least 3.1 s after each power cycle. Read before the
next reset. ZS01 over direct USB uses index 65535 for the header, then
one read per hit. Header fields are sample count, hits, capacity, idle
violations, first-to-last ticks, minimum and maximum spacing in ticks,
and ticks per microsecond. The reader rejects truncated or non-idle logs.

Each hit stores the index and TIM5 timestamp relative to the first
sample in the window, raw A/B and signed deviations from their own
125-sample block means. Either channel can cause a hit. For channel B
use abs(db) > 24 ADC counts. Group consecutive B crossings, even across
blocks. The run count per one-second window is an observed event rate,
not a periodic frequency. A run span is the time between its first and
last sampled crossings. One hit gives zero sampled span and unknown
analog pulse width. A gap between windows is unobserved.

## Post-flash observation

The [post-flash window](warm.json) contained 12500 pairs, zero idle
violations and no threshold crossings. Maximum deviations were 14.92
and 12.75 counts on A and B. Calibration succeeded. This boot is kept
separate from power cycles.

## Three full power cycles

Phases and receiver disconnected, battery telemetry 10.9 V. USB connected
after the passive measurement. No HFI or rotation commanded. All three
one-second captures had 12500 pairs and no idle violations or overflow.
The first B crossing in each capture matched the rejected calibration
block and its peak within the 1/64-count status quantization.

| Boot | Time from window start, ms | A deviation | B deviation |
|---|---:|---:|---:|
| 1 | 276.72 | -10.328 | -47.416 |
| 1 | 490.00 | -9.120 | -34.184 |
| 2 | 42.64 | -9.144 | -45.232 |
| 3 | 393.68 | -10.280 | -40.880 |
| 3 | 698.16 | -11.176 | -44.488 |

[Event CSV](events.csv). Five isolated events in 37500 pairs, or 1.67
per observed second. Mean absolute B excursion 42.44 counts, median
44.488. No adjacent B crossings. Nominal sample interval 80 us.
The two within-boot separations were 213.28 and 304.48 ms. These
short observations cannot establish periodicity or analog pulse width.
A moved in the same direction every time without exceeding threshold.
The data do not identify the physical cause. Keep the existing inhibit.
