# HW410 passive zero over the first minute

Mini FSESC 4.20, 3S at about 11.0 V, phases and receiver disconnected,
HFI_BENCH a4d2364. No HFI or drive commands. [Plot](drift.svg).

Run `python3 tests/hfi_diagnostic/bench_drift.py boot.csv` from the firmware
root while this image is running. It reads completed windows from RAM via
USB (COMM_CUSTOM_APP_DATA, ZD01 and one unsigned byte for index 0–90).
The firmware starts collection automatically. Data expire on restart.
The reader also checks the fixed profile name, firmware revision and ZC02 status.

Time starts with the first initialized FOC ADC measurement, 109 ms after
kernel start here. The exact battery connection time is unknown. Every
run accounts for 750,000 sample pairs at 12.5 kHz, including rejects.
Each row reports population statistics over accepted samples only.
The USB fraction tracks configured state, not physical cable insertion.
The warm trace after flashing is excluded from power-cycle comparisons.

| Trace | First USB active interval | Calibration end | Calibration minus 5–60 s mean A / B | 2–3 s mean minus 5–60 s mean A / B |
|---|---|---:|---:|---:|
| [1](boot1.csv) | 5–6 s | 372.1 ms | +0.627 / +0.631 | +0.143 / +0.087 |
| [2](boot2.csv) | 44–45 s | 372.1 ms | +0.567 / +0.503 | +0.041 / +0.022 |
| [3](boot3.csv) | unplugged for 60 s | 558.3 ms | +0.554 / +0.501 | +0.108 / +0.039 |

All values are ADC counts. Weight window means by n. The largest downward
step between neighboring windows occurred at the 1.50 s boundary for both
channels on all three boots. The 1500 ms wait in comm/comm_usb_serial.c
ends before usbStart and subsequent initialization in main.c. Timing alone
does not isolate a cause. The last 55 s provide an internal reference.
A later one-second average looks worth testing, but changes both delay and
sample count. Calibration timing and HFI interlocks were unchanged.
