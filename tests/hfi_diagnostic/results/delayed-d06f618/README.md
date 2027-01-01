# HW410 passive zero at 2–3 seconds

HFI_BENCH d06f618 on Mini FSESC 4.20 at 11.0 V, phases and receiver
disconnected. No motor or HFI command. The post-flash check failed at
2.12 s with peak B deviation 49.73 counts. Excluded from the three
power cycles below. Times start at the first initialized ADC callback.

| Boot | Block rejected at (s) | Peak B (limit 24) | Offline A / B at 2–3 s | Excess over 5–60 s A / B |
|---|---:|---:|---:|---:|
| 1 | 2.04 | 39.88 | 2048.273 / 2059.146 | 0.159 / 0.203 |
| 2 | 2.52 | 26.28 | 2048.258 / 2059.186 | 0.126 / 0.123 |
| 3 | 2.47 | 38.86 | 2048.283 / 2059.207 | 0.195 / 0.216 |

All three runs failed the channel B peak test. The status JSON freezes
calibration counters at rejection. Both offsets remained at 2048 and
HFI was inhibited. Each CSV contains independent ADC window statistics
including all 12500 sample pairs in [2,3) s. These continue after a
calibration reject. The rejected column tracks basic sampling conditions,
not block quality. A cal_ms value of zero means no successful calibration.
Weight mean_a and mean_b by n. The later reference is internal and USB
became active between 10 and 14 seconds. The failure preceded USB activity.

The [summary](summary.csv) reports offline estimates only. Between-boot
ranges were 0.025 and 0.061 counts. Determine the frequency and clustering
of B excursions before changing any acceptance threshold.
