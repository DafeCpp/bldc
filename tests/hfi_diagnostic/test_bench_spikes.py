import unittest
from bench_spikes import runs


class SpikeTests(unittest.TestCase):
    def test_strict_limit_and_cross_block(self):
        events = [dict(index=i, us=i*80, db=db) for i, db in
                  [(123, 24), (124, -38), (125, 29), (126, -24), (129, -25)]]
        self.assertEqual(runs(events), [
            dict(first=124, samples=2, span_us=80, peak=-38),
            dict(first=129, samples=1, span_us=0, peak=-25)])

    def test_none(self):
        self.assertEqual(runs([]), [])
