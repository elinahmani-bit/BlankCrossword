"""generator/lengths.py: answer lengths, desired against actual."""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from generator import lengths as L  # noqa: E402


class TestLengths(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cache = os.path.join(self.dir.name, 'length-demand.json')

    def tearDown(self):
        self.dir.cleanup()

    def test_report(self):
        rows = [{'answer': a} for a in ('אי', 'ספר', 'ספר', 'גן', 'שלום', 'מחברת', 'ירושלים', 'אנציקלופדיה', 'חסום')]
        with mock.patch.object(L, 'PATTERNS', 3):
            rep = L.report(rows, blocked={'חסומ'}, cache=self.cache)
            self.assertTrue(os.path.exists(self.cache))
            with mock.patch.object(L.pattern, 'generate', side_effect=AssertionError('not cached')):
                self.assertEqual(L.report(rows, blocked={'חסומ'}, cache=self.cache), rep)   # from the cache
        by = {r['label']: r for r in rep['rows']}
        self.assertEqual(rep['answers'], 7)                          # distinct grid forms, without the blocked one
        self.assertEqual((by['2']['answers'], by['3']['answers'], by['9+']['answers']), (2, 1, 1))   # 11 letters counts as 9+
        self.assertAlmostEqual(sum(r['desired'] for r in rep['rows']), 1)
        self.assertAlmostEqual(sum(r['actual'] for r in rep['rows']), 1)
        self.assertEqual(rep['patterns'], 3)
        # to_add: every length reaches its share, the most over-supplied one adds nothing
        self.assertIn(0, [r['to_add'] for r in rep['rows'] if r['desired']])
        target = max(r['answers'] / r['desired'] for r in rep['rows'] if r['desired'])
        for r in rep['rows']:
            self.assertGreaterEqual(r['answers'] + r['to_add'], round(r['desired'] * target) - 0)
        self.assertTrue(any('per-slot' in line for line in L.table(rep)))

    def test_a_rules_change_counts_again(self):
        with open(self.cache, 'w') as f:
            json.dump({'key': 'old', 'patterns': 1, 'slots': {'3': 99}}, f)
        with mock.patch.object(L, 'PATTERNS', 2):
            slots, n = L.grid_demand(self.cache)
        self.assertEqual(n, 2)
        self.assertNotEqual(slots, {3: 99})


if __name__ == '__main__':
    unittest.main()
