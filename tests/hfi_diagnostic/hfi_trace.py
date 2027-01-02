#!/usr/bin/env python3
"""Download a completed HW410 HFI trace or recheck a saved capture. Python 3.10+."""
import argparse
import binascii
import contextlib
import csv
import datetime as dt
import glob
import json
import math
import os
from pathlib import Path
import re
import secrets
import select
import sys
import time
from xml.sax.saxutils import escape

FIRMWARE = "9e646dd4ceab62f40a1d8a1c775d498f3b5681f5"
INFO = "seq count written mask errors pending start first pulse_on pulse_off last stop verified".split()
RESULT = "seq status elapsed steps pairs peak positive reference diff before after flip".split()
ROW = "us ia ib ic id iq id_ref iq_ref angle injection write_us ccr1 ccr2 ccr3 pwm controlled".split()
REG = "us errors ccmr1 ccmr2 ccer bdtr cr1 cr2 arr psc".split()
STATUS = ["idle", "running", "complete", "aborted", "timeout", "overcurrent", "invalid", "fault"]
FIELDS = {"hfi-trace-info": INFO, "hfi-measure-result": RESULT,
          "hfi-trace-row": ROW, "hfi-trace-tim1": REG}


def require(ok, message):
    if not ok:
        raise ValueError(message)


@contextlib.contextmanager
def usb(path):
    import fcntl
    import termios
    import tty
    if path == "auto":
        ports = glob.glob("/dev/cu.usbmodem*") + glob.glob("/dev/ttyACM*")
        require(len(ports) == 1, f"Specify one USB CDC port with --usb PATH. Found {ports}")
        path = ports[0]
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, termios.TIOCEXCL)
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            cfg = termios.tcgetattr(fd)
            cfg[4:6] = [termios.B115200] * 2
            termios.tcsetattr(fd, termios.TCSAFLUSH, cfg)
            yield Link(fd)
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, old)
    except termios.error as exc:
        raise OSError(f"USB serial error: {exc}") from exc
    finally:
        os.close(fd)


def crc(data):
    return binascii.crc_hqx(data, 0).to_bytes(2, "big")


def frame(data):
    require(0 < len(data) < 256, "Invalid request length")
    return bytes([2, len(data)]) + data + crc(data) + b"\x03"


def atom(token):
    if token == "nil":
        return None
    if token == "t":
        return True
    s = re.sub(r"(u32|i32|f32|u)$", "", token)
    value = int(s) if re.fullmatch(r"-?\d+", s) else float(s)
    require(math.isfinite(value), "Non-finite LispBM number")
    return value


class Link:
    """One outstanding read batch. Reject corrupt packets and ignore unrelated prints."""
    def __init__(self, fd):
        self.fd = fd
        self.buf = bytearray()
        self.tag = 1000000 + secrets.randbelow(8000000)
        self.ready = 0

    def send(self, payload):
        data = frame(payload)
        if not select.select([], [self.fd], [], 1)[1] or os.write(self.fd, data) != len(data):
            raise OSError("USB write failed")

    def read(self, command, deadline):
        while time.monotonic() < deadline:
            if self.buf:
                h = self.buf[0]
                require(h in (2, 3), "Unexpected VESC header")
                if len(self.buf) >= h:
                    n = int.from_bytes(self.buf[1:h], "big")
                    require(0 < n <= 1024, "Invalid VESC length")
                    end = h + n
                    if len(self.buf) >= end + 3:
                        data = bytes(self.buf[h:end])
                        require(self.buf[end:end+3] == crc(data) + b"\x03", "Bad VESC CRC or footer")
                        del self.buf[:end+3]
                        if data[0] == command:
                            return data[1:]
                        continue
            if not select.select([self.fd], [], [], max(0, deadline-time.monotonic()))[0]:
                break
            block = os.read(self.fd, 4096)
            if not block:
                raise OSError("Disconnected")
            self.buf.extend(block)
        raise TimeoutError(f"No matching VESC response for command {command}")

    def identify(self, expected):
        self.send(b"\x00")
        version = self.read(0, time.monotonic()+2)
        require(version.startswith(b"\x07\x00410\x00") and len(version) >= 18,
                "Expected VESC 7.00 HW410, stopped before REPL")
        self.send(b"\x9d")
        fw = self.read(157, time.monotonic()+2)
        commit = fw[3:].split(b"\0")[0].decode("ascii")
        require(fw[:2] == b"\x07\x00" and commit == expected,
                f"Unexpected firmware commit {commit!r}, stopped before REPL")
        return {"hardware": "410", "version": "7.00", "commit": commit}

    def query(self, name, sequence=None, indices=(None,)):
        fields = FIELDS[name]
        requests = {}
        for index in indices:
            self.tag += 1
            args = "" if index is None else f" {int(sequence)}u32 {int(index)}"
            requests[self.tag] = f"(cons {self.tag} ({name}{args}))"
        # done_callback truncates at 128 bytes. print emits each argument separately.
        expr = "(print " + " ".join(requests.values()) + ")\0"
        time.sleep(max(0, self.ready-time.monotonic()))
        self.send(b"\x8a" + expr.encode("ascii"))
        deadline = time.monotonic()+2
        found = {}
        while len(found) < len(requests):
            msg = self.read(135, deadline).decode("ascii", "replace").strip("\0\r\n ")
            match = re.search(r"\((\d+)(?: ([^()]*))?\)$", msg)
            if not match or int(match[1]) not in requests:
                continue
            tag = int(match[1])
            require(tag not in found, "Duplicate reply")
            values = [atom(v) for v in (match[2] or "").split()]
            require(len(values) == len(fields), f"{name} missing or truncated, check sequence and firmware")
            found[tag] = dict(zip(fields, values))
        # Firmware rejects REPL commands within 500 ms of the previous evaluation.
        self.ready = time.monotonic()+0.55
        return [found[key] for key in requests]


def capture(link, expected=FIRMWARE):
    device = link.identify(expected)
    info = link.query("hfi-trace-info")[0]
    seq = info["seq"]
    require(type(seq) is int and 0 < seq <= 0xffffffff, "Missing sequence")
    result = link.query("hfi-measure-result")[0]
    require(result["seq"] == seq and result["status"] in range(2, 8), "Not a completed trace")
    if info["pending"]:
        info = link.query("hfi-trace-info")[0]
    require(info["seq"] == seq and not info["pending"], "Verification pending or sequence changed")
    count = info["count"]
    require(type(count) is int and 0 <= count <= 126 and 0 <= info["mask"] < 64, "Bad trace bounds")
    slots = [i for i in range(6) if info["mask"] & (1 << i)]
    regs = []
    for i in range(0, len(slots), 4):
        part = slots[i:i+4]
        values = link.query("hfi-trace-tim1", seq, part)
        regs.extend(dict(slot=k, **r) for k, r in zip(part, values))
    rows = []
    for i in range(0, count, 4):
        rows.extend(link.query("hfi-trace-row", seq, range(i, min(i+4, count))))
    require(info == link.query("hfi-trace-info")[0] and result == link.query("hfi-measure-result")[0],
            "Trace changed while reading")
    return dict(device=device, utc=dt.datetime.now(dt.timezone.utc).isoformat(),
                info=info, result=result, regs=regs, rows=rows)


def reg_errors(r):
    on = r["slot"] == 1
    mode = 0x60 if on else 0x40
    errors = 0
    if r["ccmr1"] & 0x7373 != mode * 0x101 or r["ccmr2"] & 0x73 != mode:
        errors |= 1
    if r["ccer"] & 0xfff != (0x555 if on else 0x111):
        errors |= 2
    if r["bdtr"] & 0xd300 != 0x8000:
        errors |= 4
    if r["cr1"] & 0x6b != 0x21 or not r["cr2"] & 1:
        errors |= 8
    if r["arr"] != 6720 or r["psc"]:
        errors |= 16
    return errors


def analyze(data):
    t, r, rows = data["info"], data["result"], data["rows"]
    regs = {a["slot"]: a for a in data["regs"]}
    problems = []
    def check(ok, message):
        if not ok:
            problems.append(message)

    require(type(r["status"]) is int and 0 <= r["status"] < len(STATUS), "Invalid status")
    require(all(type(row[k]) in (int, float) and math.isfinite(row[k])
                for row in rows for k in ROW), "Invalid sample data")
    require(t["seq"] == r["seq"] and t["seq"] > 0, "Sequence mismatch")
    # Keep shutdown verification independent of signal quality and pre-stop faults.
    shutdown = (not t["pending"] and t["mask"] & 0x3c == 0x3c
                and t["errors"] & (64 | 128 | 256) == 0
                and len(regs) == len(data["regs"])
                and all(i in regs and not (reg_errors(regs[i]) | regs[i]["errors"])
                        for i in range(2, 6))
                and 0 <= t["stop"] == regs[2]["us"] <= r["elapsed"]
                and t["verified"] == regs[5]["us"]
                and all(-1 <= regs[i]["us"]-t["stop"]-delay <= 2001
                        for i,delay in enumerate((1000,10000,100000),3)))
    check(shutdown, "TIM1 shutdown not verified")
    check(r["status"] == 2, "Measurement " + STATUS[r["status"]])
    check(not t["pending"] and t["mask"] == 63 and len(data["regs"]) == len(regs) == 6
          and set(regs) == set(range(6)), "Incomplete TIM1 verification")
    check(not t["errors"], f"Firmware error mask {t['errors']:#x}")
    for slot, reg in regs.items():
        flags = reg_errors(reg) | reg["errors"]
        check(not flags, f"TIM1 slot {slot} mask {flags:#x}")
    for slot, key in [(1, "first"), (2, "stop"), (5, "verified")]:
        check(slot in regs and regs[slot]["us"] == t[key], f"TIM1 {key} timestamp")
    for slot, delay in enumerate((1000, 10000, 100000), 3):
        check(slot in regs and -1 <= regs[slot]["us"] - t["stop"] - delay <= 2001,
              f"Missing or late {delay//1000} ms verification")
    writes = [a for a in rows if a["write_us"] >= 0]
    check(t["count"] == len(rows) == r["steps"] == 80 and r["pairs"] == 40, "Expected 80 steps, 40 pairs")
    check(t["written"] == len(writes) == 79 and rows[:-1] == writes, "Expected 79 V7 writes")
    check(0 <= t["start"] <= t["first"] < t["pulse_on"] < t["pulse_off"] < t["last"]
          < t["stop"] <= r["elapsed"] <= 10000, "Invalid event order or 10 ms limit exceeded")
    check(writes and writes[0]["write_us"] == t["first"] and writes[-1]["write_us"] == t["last"],
          "First or last V7 write mismatch")
    check(all(0 <= a["us"] <= t["stop"] for a in rows) and
          all(40 <= b["us"]-a["us"] <= 120 for a,b in zip(rows, rows[1:])), "FOC sample timing")
    check(all(a["us"] <= a["write_us"] < b["us"] for a,b in zip(rows, rows[1:])), "V7 write timing")
    check(all(a["controlled"] == 1 and a["pwm"] == int(i > 0) for i,a in enumerate(rows)),
          "Unexpected PWM or control state")
    check(all(a["iq_ref"] == 0 for a in rows), "Nonzero Iq target")
    check(all(abs(a["ia"] + a["ib"] + a["ic"]) <= 1e-4 for a in rows), "Inconsistent phase currents")
    peak = max((abs(a[k]) for a in rows for k in ("ia", "ib", "ic")), default=0)
    check(peak < 5 and abs(peak-r["peak"]) < 1e-4, "Phase peak mismatch or >= 5 A")
    pulse = t["pulse_off"] - t["pulse_on"] if 0 <= t["pulse_on"] <= t["pulse_off"] else None
    check(pulse is not None and abs(pulse-2560) <= 80, "Id pulse outside 2560 ± 80 us")
    if len(rows) == 80:
        amp = rows[16]["id_ref"]
        check(.1 <= amp <= .5 and all(a["id_ref"] == (amp if 16 <= i < 48 else 0)
                                        for i,a in enumerate(rows)), "Unexpected Id target")
        check(all(rows[i]["us"] <= t[key] < rows[i+1]["us"]
                  for i,key in [(16,"pulse_on"), (48,"pulse_off")]), "Id edge mismatch")
        check(6200 <= rows[-1]["us"]-rows[0]["us"] <= 6440, "Unexpected FOC window")
        check(rows[-1]["write_us"] == -1 and rows[-1]["injection"] == 0, "Unexpected final injection")
    if writes:
        v = writes[0]["injection"]
        check(.1 <= v <= .4 and all(a["injection"] == (-v if i%2 else v)
                                    for i,a in enumerate(writes)), "Injection polarity or amplitude")
        check(all(0 <= a[k] <= 6720 for a in writes for k in ("ccr1","ccr2","ccr3")), "Invalid CCR")
    if r["status"] == 2:
        a, b = r["positive"], r["reference"]
        check(abs(b) >= .01 and a*b > 0 and math.isclose((b-a)/b, r["diff"], abs_tol=.0002, rel_tol=.0002),
              "Invalid Single Pulse response")
        angle = r["after"] - r["before"] - (math.pi if r["flip"] else 0)
        check(abs(math.remainder(angle, 2*math.pi)) < 1e-4, "Angle correction inconsistent with flip")
    return dict(verdict="FAIL" if problems else "PASS", status=STATUS[r["status"]],
                tim1_shutdown="PASS" if shutdown else "UNVERIFIED",
                issues=problems, sampled_peak_A=peak, id_target_us=pulse,
                write_span_us=t["last"]-t["first"] if writes else None,
                enable_to_stop_us=t["stop"]-t["start"] if t["start"] >= 0 else None)


def plot(data, report):
    """Standalone SVG, including partial traces. No browser scripts or third-party packages."""
    rows, t = data["rows"], data["info"]
    writes = [r for r in rows if r["write_us"] >= 0]
    control = [r for r in rows if r["controlled"]]
    colors = ["#1265ab", "#cf5725", "#008474", "#8148aa"]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="1160" '
           'font-family="Helvetica,Arial,sans-serif" fill="#192d43">',
           '<rect width="100%" height="100%" fill="white"/>']

    def label(x, y, text, size=14, color="#192d43", anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                   f'fill="{color}">{escape(str(text))}</text>')

    label(32, 40, f"HW410    /    HFI Single Pulse     #{t['seq']}", 25)
    label(1125, 40, report["verdict"], 24, "#007665" if not report["issues"] else "#bd380c", "end")
    label(32, 71, f"{data['utc']}    •    {len(rows)} FOC samples    •    {len(writes)} V7 writes"
          f"    •    sampled peak {report['sampled_peak_A']:.3f} A    •    TIM1 mask {t['mask']:#x}", 16)
    label(32, 96, "Software timing from request (ms)     /     Blue shading = positive Id target"
          "     /     Red line = PWM stop command")
    end = max(1000, t["stop"], max((a["us"] for a in rows), default=0))
    scale = math.ceil(end/1000)*1000
    def x(us):
        return 95+1010*us/scale

    panels = [
        ("Phase current   A", rows, ["ia","ib","ic"], 1),
        ("FOC current   A", control, ["id","iq","id_ref","iq_ref"], 1),
        ("HFI request   V", writes, ["injection"], 1),
        ("TIM1 compare   %", writes, ["ccr1","ccr2","ccr3"], 100/6720),
        ("HFI angle   rad", control, ["angle"], 1)]
    for j,(title, samples, keys, factor) in enumerate(panels):
        top = 151+194*j
        label(32, top-16, title, 17)
        values = [a[k]*factor for a in samples for k in keys]
        lo, hi = min(values, default=0), max(values, default=0)
        if factor == 1:
            lo, hi = min(lo,0), max(hi,0)
        pad = max(.01, (hi-lo)*.08)
        lo, hi = lo-pad, hi+pad
        def y(v):
            return top + 130*(hi-v)/(hi-lo)
        if 0 <= t["pulse_on"] < t["pulse_off"] <= scale:
            left = x(t["pulse_on"])
            svg.append(f'<rect x="{left}" y="{top}" width="{x(t["pulse_off"])-left}" height="130" fill="#eaf4fc"/>')
        for i in range(5):
            v = lo + i*(hi-lo)/4
            label(83, y(v)+4, f"{v:.3g}", 12, anchor="end")
            svg.append(f'<path d="M95 {y(v)}h1010" stroke="#dae2e9"/>')
        for i in range(9):
            us = scale*i/8
            label(x(us), top+148, f"{us/1000:g}", 12, anchor="middle")
            svg.append(f'<path d="M{x(us)} {top}v130" stroke="#dce4ec"/>')
        if t["stop"] >= 0:
            svg.append(f'<path d="M{x(t["stop"])} {top}v130" stroke="#c63f30" stroke-dasharray="4 3"/>')
        if not samples:
            label(495, top+65, "No samples recorded")
        for i,key in enumerate(keys):
            label(700+i*105, top-16, key, 15, colors[i])
            points = []
            for a in samples:
                px = x(a["write_us" if samples is writes else "us"])
                py = y(a[key]*factor)
                points.append(f"{px:.2f},{py:.2f}")
                if len(samples) == 1:
                    svg.append(f'<circle cx="{px}" cy="{py}" r="3" fill="{colors[i]}"/>')
            dash = ' stroke-dasharray="6 3"' if key.endswith("_ref") else ""
            svg.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{colors[i]}"'
                       f' stroke-width="1.8"{dash}/>')
    label(32, 1113, "TIM1 snapshots    /    µs")
    for a in data["regs"]:
        flag = reg_errors(a) | a["errors"]
        label(235+a["slot"]*150, 1113, f'{a["slot"]}   {a["us"]}   {"!" if flag else "✓"}',
              14, "#bd380c" if flag else "#007665")
    label(32, 1143, f"TIM1 stop   {report['tim1_shutdown']}     /     Register readback cannot establish physical gate timing. See report.json for checks.")
    return "\n".join(svg+["</svg>"])


def export(data, out):
    out.mkdir(parents=True, exist_ok=False)
    def save(name, value):
        (out/name).write_text(json.dumps(value, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    save("capture.json", data)
    report = analyze(data)
    save("report.json", report)
    for name, fields, records in [("samples", ROW, data["rows"]), ("tim1", ["slot"]+REG, data["regs"])]:
        with (out/(name+".csv")).open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(records)
    (out/"trace.svg").write_text(plot(data, report), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--usb", metavar="PORT", help="macOS/Linux USB CDC path or auto")
    source.add_argument("--input", type=Path, help="Recheck capture.json offline")
    parser.add_argument("--commit", default=FIRMWARE, help="Expected 40-character trace firmware hash")
    parser.add_argument("--out", type=Path, help="New directory, never overwritten")
    args = parser.parse_args()
    try:
        if args.out and args.out.exists():
            raise FileExistsError(f"Output directory already exists: {args.out}")
        if args.input:
            data = json.loads(args.input.read_text(encoding="utf-8"))
        else:
            require(re.fullmatch("[0-9a-f]{40}", args.commit), "Use a full firmware hash")
            with usb(args.usb) as link:
                data = capture(link, args.commit)
        out = args.out or Path(dt.datetime.now().strftime("hfi-%Y%m%d-%H%M%S-%f"))
        report = export(data, out)
        print(out.resolve())
        print(json.dumps(report, indent=2))
        return 1 if report["issues"] else 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, ImportError) as exc:
        print(f"Capture error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
