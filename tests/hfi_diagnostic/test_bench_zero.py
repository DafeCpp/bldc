"""Decode a bench capture and reject inconsistent status without USB."""
import struct
import unittest

from bench_zero import decode


class BenchZeroTest(unittest.TestCase):
    def setUp(self):
        self.words = [27, 4640, 4608, 4608, 25, 7, 0, 0, 2051, 2059, 11077,
                      1049270, 1054715, 2046, 2058, 11067, 4369, 18504, 26696,
                      26647, 16975, 52, 54, 909, 551]
        self.conf = bytearray(488)
        self.conf[:4] = bytes.fromhex("57ad8f53")
        struct.pack_into(">2f", self.conf, 280, 1049270/512, 1054715/512)

    def test_capture(self):
        row = decode(b"ZC02" + struct.pack(">25I", *self.words), self.conf)
        self.assertTrue(row["verified"])
        self.assertEqual(row["mean_span"], [0.8125, 0.84375])

    def test_delayed(self):
        self.words[1:4] = [37500, 12500, 12500]
        self.words[11:13] = [25607513, 25742019]
        struct.pack_into(">2f", self.conf, 280, 25607513/12500, 25742019/12500)
        for flags, ok in [(27, True), (25, False), (91, False)]:
            self.words[0] = flags
            packet = b"ZC03" + struct.pack(">25I", *self.words)
            self.assertEqual(decode(packet, self.conf)["verified"], ok)

    def test_exclusions(self):
        self.words[1:4] = [37500, 12500, 12500]
        self.words[11:13] = [2048*12250, 2059*12250]
        self.words[24] = 45*64
        struct.pack_into(">2f", self.conf, 280, 2048, 2059)
        for blocks in ([0, 99], [1, 2], [4, 4], [3, 100]):
            packet = b"ZC04" + struct.pack(">31I", *self.words, 2, *blocks, 0, 512000, 514750)
            if blocks == [0, 99]:
                self.assertTrue(decode(packet, self.conf)["verified"])
            else:
                with self.assertRaises(ValueError):
                    decode(packet, self.conf)

    def test_bad_status(self):
        for index, value in [(0, 25), (2, 4607), (10, 10499), (11, 1049271),
                             (16, 0x555), (19, 0), (20, 36*4096+1),
                             (21, 193), (24, 1537)]:
            with self.subTest(index=index):
                words = self.words.copy()
                words[index] = value
                packet = b"ZC02" + struct.pack(">25I", *words)
                self.assertFalse(decode(packet, self.conf)["verified"])
