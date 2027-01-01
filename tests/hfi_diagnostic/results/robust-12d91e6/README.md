# Passive HW410 calibration with isolated block exclusions

HFI_BENCH 12d91e6, Mini FSESC 4.20, motor phases and receiver disconnected,
10.8–10.9 V. Three power cycles. The separate post-flash warm.json is
excluded. No HFI or drive commands. Times start at initialized ADC sampling.

| Boot | Blocks discarded (zero-based) | Pairs retained | Offset A | Offset B | A minus later mean | B minus later mean |
|---|---|---:|---:|---:|---:|---:|
| 1 | 36, 73, 84 | 12125 | 2048.380 | 2059.021 | −0.164 | −0.037 |
| 2 | 5 | 12375 | 2048.422 | 2059.051 | +0.061 | +0.111 |
| 3 | none | 12500 | 2048.581 | 2059.114 | +0.038 | +0.066 |

All three runs completed at 3000 ms. Between-boot ranges were 0.201 and
0.093 ADC counts. The first run reached the three-block limit. The
largest absolute differences from the corresponding 5–60 s means were
0.164 and 0.111 counts. These means are internal references. Three starts
do not establish a field success rate or validate operation under load.

[Summary](summary.csv). Each boot JSON includes the ZC04 status and
ZS01 events. For each channel, sum the four CSV window totals (n times
mean, rounded to the nearest integer) in [2000,3000) ms. Subtract the
sum of sa or sb from all excluded event records. Divide by the retained
pair count and compare to the float32 offsets. All six values agreed
within 0.00013 counts. Excluded block IDs matched event index divided
by 125 with the fractional part discarded. No other blocks were removed.
