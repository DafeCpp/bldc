"""Read paired passive ADC events on HW410. No motor or HFI commands."""
import argparse
import json
from pathlib import Path
import struct
from bench_zero import read, decode
from hfi_trace import usb, require

FW = '12d91e6ca3ce9ee6c1de483ade65740d81b55666'
PREVIOUS = '0e4198dd93c4cabec21983ba4b224357b6b560f3'


def packet(link, i):
    key = b'ZS01' + i.to_bytes(2, 'big')
    p = read(link, 36, key)
    require(len(p) == 38 and p[:6] == key, 'Spike response')
    return struct.unpack('>8I', p[6:])


def runs(events):
    groups = []
    for e in events:
        if abs(e['db']) <= 24:
            continue
        if not groups or e['index'] != groups[-1][-1]['index'] + 1:
            groups.append([])
        groups[-1].append(e)
    return [dict(first=g[0]['index'], samples=len(g), span_us=g[-1]['us']-g[0]['us'],
                 peak=max((e['db'] for e in g), key=abs)) for g in groups]


def capture(link, commit):
    link.identify(commit)
    require(read(link, 0)[26:].startswith(b'HFI_BENCH\0'), 'Not bench firmware')
    z = decode(read(link, 36, b'ZC03' if commit == PREVIOUS else b'ZC04'), read(link, 14))
    require(z['idle_snapshot'], 'Not idle')
    h = packet(link, 65535)
    n, hits, cap, rejected, span, low, high, hz = h
    require(n == 12500 and hits <= cap == 256 and not rejected and hz == 14, 'Invalid or truncated capture')
    require(abs(span/hz - 999920) < 80 and low > 0, 'Unexpected sample timing')
    events = []
    for i in range(hits):
        j, t, a, b, sa, sb, size, limit = packet(link, i)
        require(j < n and size == 125 and limit == 24 and t <= span, 'Invalid event')
        require(not events or (j > events[-1]['index'] and t > events[-1]['ticks']), 'Order')
        da, db = (a*size-sa)/size, (b*size-sb)/size
        require(max(abs(da),abs(db)) > limit, 'Below threshold')
        events.append(dict(index=j, ticks=t, us=t/hz, a=a, b=b, da=da, db=db, sa=sa, sb=sb))
    require(packet(link, 65535) == h, 'Changed capture')
    if 'blocks' in z and z['verified']:
        require([e['index']//125 for e in events] == z['blocks'], 'Excluded blocks disagree')
        require(all((abs(e['da'])>24) != (abs(e['db'])>24) for e in events), 'Paired fault')
        for k in 'ab':
            require(sum(e['s'+k] for e in events) == z['removed_'+k], 'Block sum mismatch')
    return dict(header=h, status=z, events=events, runs=runs(events))


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('file', type=Path)
    args.add_argument('--usb', default='auto')
    args.add_argument('--commit', default=FW)
    a = args.parse_args()
    with usb(a.usb) as link:
        result = capture(link, a.commit)
    with a.file.open('x') as out:
        json.dump(result, out, indent=2)
    print(result['header'], result['status'])
    print(len(result['runs']), result['runs'][:15])
