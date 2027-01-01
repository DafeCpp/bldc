"""Read the first minute of passive ADC statistics. Does not start calibration."""
import argparse
import csv
import math
import struct
import time
from pathlib import Path
from bench_zero import read, decode
from hfi_trace import usb, require

FW = '12d91e6ca3ce9ee6c1de483ade65740d81b55666'
PREVIOUS = 'd06f618a99f577aa2aec2485b9e38f63b1215290'
LEGACY = 'a4d23643a305d97106eb35c9be2f1b29cee95b96'


def window(link, index):
    tag = b'ZD01' + bytes([index])
    data = read(link, 36, tag)
    require(data[:5] == tag and len(data) == 49, 'Drift response')
    return struct.unpack('>11I', data[5:])


def capture(link, commit):
    link.identify(commit)
    require(read(link, 0)[26:].startswith(b'HFI_BENCH\0'), 'Wrong bench')
    deadline = time.monotonic() + 70
    while window(link, 0)[0] < 91:
        require(time.monotonic() < deadline, 'Incomplete trace')
        time.sleep(1)
    tag = b'ZC02' if commit == LEGACY else (
        b'ZC03' if commit in (PREVIOUS, '0e4198dd93c4cabec21983ba4b224357b6b560f3') else b'ZC04')
    status = decode(read(link, 36, tag), read(link, 14))
    require(status['idle_snapshot'], 'Expected idle TIM1')
    rows = []
    end = 0
    for i in range(91):
        count, start, cal, n, rejected, a, b, aa, bb, mv, active = window(link, i)
        require(count == 91 and active <= n, 'Invalid counters')
        begin = end
        end += 50 if i < 20 else 250 if i < 36 else 1000
        row = dict(start_ms=begin, end_ms=end, adc_start_kernel_ms=start/10,
                   cal_ms=cal/10, verified=int(status['verified']), n=n, rejected=rejected,
                   usb_fraction=active/n if n else None, bus_mv=mv/n if n else None)
        for k, total, sq, offset in zip('ab', (a,b), (aa,bb), status['offsets']):
            row['cal_'+k] = offset
            row['mean_'+k] = total/n if n else None
            row['sd_'+k] = math.sqrt(max(0, sq/n - (total/n-2048)**2)) if n else None
        rows.append(row)
    if commit != LEGACY and status["verified"]:
        selected = [r for r in rows if 2000 <= r["start_ms"] < 3000]
        require(cal == 30000 and sum(r["n"] for r in selected) == 12500
                and all(r["rejected"] == 0 for r in selected), "Window mismatch")
        for k in "ab":
            require(sum(round(r["n"]*r["mean_"+k]) for r in selected) == status["sum_"+k] + status.get("removed_"+k, 0),
                    "ADC sum mismatch")
    return rows


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('csv', type=Path)
    args.add_argument('--usb', default='auto')
    args.add_argument('--commit', default=FW)
    a = args.parse_args()
    with usb(a.usb) as link:
        rows = capture(link, a.commit)
    with a.csv.open('x', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    print(rows[0], rows[-1])
