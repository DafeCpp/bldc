"""Synthetic USB CDC + LispBM test. No physical device or motor access."""
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

import hfi_trace as h


def fixture():
    rows = []
    for i in range(80):
        us = 80*(i+1)
        a = round(.6*(-1)**i + .2*math.sin(i/8), 6)
        b = round(-a*.4, 6)
        ref = .3 if 16 <= i < 48 else 0.
        row = [us, a, b, round(-a-b, 6), round(ref+.1*(-1)**i, 6), .02, ref, 0.,
               round(.6*math.exp(-i/25), 6), .4*(-1)**i if i < 79 else 0.,
               us+40 if i < 79 else -1, 3360+90*(-1)**i, 3300, 3400, int(i>0), 1]
        rows.append(dict(zip(h.ROW, row)))
    peak = max(abs(a["ia"]) for a in rows)
    regs = []
    for slot, us in enumerate([0,120,6400,7400,16400,106400]):
        mode = [0x6868,0x6868,0x1555] if slot == 1 else [0x4848,0x6848,0x1111]
        regs.append(dict(slot=slot, **dict(zip(h.REG, [us,0,*mode,0x8c38,0xb1,1,6720,0]))))
    return dict(utc="SYNTHETIC TEST", device={"hardware":"410","version":"7.00","commit":h.FIRMWARE},
                rows=rows, regs=regs,
                result=dict(zip(h.RESULT,[1,2,6401,80,40,peak,1.2,1.,-.2,0.,0.,None])),
                info=dict(zip(h.INFO,[1,80,79,63,0,None,80,120,1360,3920,6360,6400,106400])))


def token(v):
    if v is None:
        return "nil"
    if isinstance(v,float):
        return f"{v:.6f}f32"
    return str(v) + ("u" if v >= 0 else "")


def emulate(master, data, errors):
    def read(n):
        buf = b""
        while len(buf) < n:
            buf += os.read(master,n-len(buf))
        return buf

    try:
        queries = 0
        while queries < 2:
            header = read(2)
            payload = read(header[1])
            assert header+payload+read(3) == h.frame(payload)
            if payload == b"\0":
                reply = h.frame(b"\0\x07\x00410\0"+bytes(12))
            elif payload == b"\x9d":
                reply = h.frame(b"\x9d\x07\x00\x00"+h.FIRMWARE.encode()+b"\0\0")
            else:
                assert payload[0] == 138 and payload[-1] == 0
                expr = payload[1:-1].decode()
                pattern = r" \(cons (\d+) \((hfi-[a-z0-9-]+)(?: 1u32 (\d+))?\)\)"
                assert re.sub(pattern,"",expr) == "(print)"
                reply = h.frame(b"\x87> t")
                for tag, name, idx in re.findall(pattern, expr):
                    if name == "hfi-trace-info":
                        row = data["info"]
                    elif name == "hfi-measure-result":
                        queries += 1
                        row = data["result"]
                    elif name == "hfi-trace-row":
                        row = data["rows"][int(idx)]
                    elif name == "hfi-trace-tim1":
                        row = data["regs"][int(idx)]
                    else:
                        raise AssertionError(name)
                    text = f"({tag} " + " ".join(token(row[k]) for k in h.FIELDS[name]) + ")"
                    assert len(text) < 256
                    reply += h.frame(b"\x87"+text.encode())
            for i in range(0,len(reply),37):
                os.write(master,reply[i:i+37])
    except Exception as exc:
        errors.append(exc)


class TestTrace(unittest.TestCase):
    def test_serial(self):
        data = fixture()
        master, slave = os.openpty()
        errors = []
        thread = threading.Thread(target=emulate,args=(master,data,errors),daemon=True)
        try:
            with h.usb(os.ttyname(slave)) as link, patch.object(time,"sleep"):
                thread.start()
                got = h.capture(link)
                thread.join(1)
                self.assertFalse(errors)
                self.assertFalse(thread.is_alive())
                for key in ["rows","regs","info","result","device"]:
                    self.assertEqual(got[key],data[key])
                self.assertEqual(h.analyze(got)["verdict"],"PASS")
        finally:
            os.close(slave)
            os.close(master)

    def test_invalid(self):
        for part,key,value in [("info","errors",32), ("info","written",78),
                               ("info","verified",6400), ("result","diff",0.5),
                               ("result","steps",2), ("result","peak",5.)]:
            d=fixture()
            d[part][key]=value
            self.assertEqual(h.analyze(d)["verdict"],"FAIL",key)
        for group,index,key,value in [("regs",3,"ccer",0x115),("regs",5,"us",106410),
                                      ("rows",1,"injection",.4),("rows",15,"iq_ref",.3),
                                      ("rows",0,"write_us",200),("rows",18,"id_ref",0)]:
            d=fixture()
            d[group][index][key]=value
            self.assertEqual(h.analyze(d)["verdict"],"FAIL",key)

    def test_shutdown_independent_of_response(self):
        d = fixture()
        d["result"].update(status=6, positive=None, reference=None, diff=None)
        self.assertEqual(h.analyze(d)["verdict"], "FAIL")
        self.assertEqual(h.analyze(d)["tim1_shutdown"], "PASS")
        d["regs"][4]["ccmr1"] = 0x6868
        self.assertEqual(h.analyze(d)["tim1_shutdown"], "UNVERIFIED")
        d["result"]["seq"] += 1
        with self.assertRaises(ValueError):
            h.analyze(d)

    def test_protocol(self):
        self.assertEqual(h.crc(b"123456789"), b"\x31\xc3")
        self.assertEqual(h.atom("123u32"),123)
        self.assertEqual(h.atom("t"),True)
        with self.assertRaises(ValueError):
            h.atom("nanf32")
        link=h.Link(-1)
        link.buf.extend(b"\x02\x01\x00\x01\x00\x03")
        with self.assertRaisesRegex(ValueError,"CRC"):
            link.read(0,time.monotonic()+1)
        with patch.object(link,"send") as send, patch.object(link,"read",return_value=b"\x06\x06410\0"):
            with self.assertRaises(ValueError):
                h.capture(link)
            send.assert_called_once_with(b"\0")

    def test_wrong_commit_and_missing_data(self):
        link = h.Link(-1)
        replies = [b"\x07\x00410\0"+bytes(12), b"\x07\0\0wrong\0"]
        with patch.object(link, "send") as send, patch.object(link, "read", side_effect=replies):
            with self.assertRaisesRegex(ValueError, "commit"):
                h.capture(link)
            self.assertEqual(send.call_count, 2)
        with patch.object(link, "send"), patch.object(link, "read",
                return_value=f"({link.tag+1})".encode()):
            with self.assertRaisesRegex(ValueError, "missing"):
                link.query("hfi-trace-info")

    def test_export(self):
        with tempfile.TemporaryDirectory() as folder:
            for n in (80, 1, 0):
                d=fixture()
                d["rows"]=d["rows"][:n]
                if n != 80:
                    d["result"].update(status=3,positive=None,reference=None,diff=None)
                path=Path(folder)/str(n)
                report=h.export(d,path)
                self.assertEqual(report["verdict"],"PASS" if n==80 else "FAIL")
                self.assertEqual(h.analyze(json.loads((path/"capture.json").read_text())),report)
                ET.parse(path/"trace.svg")
                self.assertEqual(len((path/"samples.csv").read_text().splitlines()),n+1)
                with self.assertRaises(FileExistsError):
                    h.export(d,path)


if __name__ == "__main__":
    unittest.main()
