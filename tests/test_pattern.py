"""Tests for generator/pattern.py. Run: python3 -m unittest discover -s tests"""

import collections
import glob
import json
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))
from generator import pattern as P  # noqa: E402

PUZZLES = os.path.expanduser('~/Insync/Crosswords')


def newspaper_patterns():
    """Black-cell patterns of the completed newspaper puzzles in the crosswords folder."""
    result = []
    for path in sorted(glob.glob(os.path.join(PUZZLES, '*.json'))):
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        grid = data.get('grid', [])
        if 'solution' in data or 'generated' in data:     # made by 🎲, not the newspaper
            continue
        if grid and isinstance(grid[0], str) and not any('_' in row for row in grid):
            result.append((os.path.basename(path), P.from_strings(grid)))
    return result


class TestRules(unittest.TestCase):
    def test_adjacent_black_cells(self):
        p = P.from_strings(['..__', '____', '____', '____'])
        self.assertTrue(any('adjacent' in x for x in P.rule_problems(p)))
        p = P.from_strings(['.___', '.___', '____', '____'])
        self.assertTrue(any('adjacent' in x for x in P.rule_problems(p)))

    def test_boxed_in_letter(self):
        # The corner letter has black cells to its left and below it
        p = P.from_strings(['_.__', '.___', '____', '____'])
        self.assertEqual(P.rule_problems(p), ['letter at (0,0) belongs to no word'])

    def test_valid_pattern(self):
        self.assertEqual(P.rule_problems(P.from_strings(['_.__', '____', '__._', '____'])), [])


class TestSlots(unittest.TestCase):
    def test_slots_skip_single_letters(self):
        p = P.from_strings(['_.__', '____', '__._', '____'])
        found = {(s.kind, s.line, s.start, s.length) for s in P.slots(p)}
        self.assertEqual(found, {
            ('row', 0, 2, 2), ('row', 1, 0, 4), ('row', 2, 0, 2), ('row', 3, 0, 4),
            ('col', 0, 0, 4), ('col', 1, 1, 3), ('col', 2, 0, 2), ('col', 3, 0, 4),
        })

    def test_slot_cells_in_reading_order(self):
        p = P.from_strings(['____', '____', '____', '____'])
        row = next(s for s in P.slots(p) if s.kind == 'row' and s.line == 1)
        col = next(s for s in P.slots(p) if s.kind == 'col' and s.line == 2)
        self.assertEqual(row.cells, ((1, 0), (1, 1), (1, 2), (1, 3)))   # column 1 (rightmost) first
        self.assertEqual(col.cells, ((0, 2), (1, 2), (2, 2), (3, 2)))   # top row first

    def test_every_letter_in_a_slot(self):
        p = P.generate(random.Random(3))
        covered = {cell for s in P.slots(p) for cell in s.cells}
        letters = {(r, c) for r in range(P.SIZE) for c in range(P.SIZE) if not p[r][c]}
        self.assertEqual(covered, letters)


class TestGenerate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = random.Random(1234)
        cls.patterns = [P.generate(rng) for _ in range(200)]

    def test_rules_and_limits(self):
        for p in self.patterns:
            self.assertEqual(P.rule_problems(p), [], P.to_strings(p))
            self.assertEqual(P.limit_problems(p), [], P.to_strings(p))

    def test_size(self):
        for p in self.patterns:
            self.assertEqual(len(p), P.SIZE)
            self.assertTrue(all(len(row) == P.SIZE for row in p))

    def test_patterns_differ(self):
        self.assertEqual(len(set(self.patterns)), len(self.patterns))

    def test_seed_is_reproducible(self):
        self.assertEqual(P.generate(random.Random(99)), P.generate(random.Random(99)))

    def test_length_mix_close_to_newspaper(self):
        # Newspaper shares (%), from 31 puzzles: 2: 8.6, 3: 29.5, 4: 21.1, 5: 23.4, 6: 12.9, 7+: 4.6
        newspaper = {2: 8.6, 3: 29.5, 4: 21.1, 5: 23.4, 6: 12.9, 7: 4.6}
        counts = collections.Counter(min(n, 7) for p in self.patterns for n in P.stats(p)['lengths'])
        total = sum(counts.values())
        for n, share in newspaper.items():
            self.assertAlmostEqual(100 * counts[n] / total, share, delta=8, msg=f'length {n}')

    def test_strings_round_trip(self):
        for p in self.patterns[:10]:
            self.assertEqual(P.from_strings(P.to_strings(p)), p)


@unittest.skipUnless(newspaper_patterns(), f'no completed puzzles in {PUZZLES}')
class TestNewspaper(unittest.TestCase):
    def test_newspaper_patterns_obey_rules(self):
        """The rules hold in every newspaper puzzle."""
        for name, p in newspaper_patterns():
            self.assertEqual(P.rule_problems(p), [], name)

    def test_limits_fit_most_newspaper_puzzles(self):
        """The limits describe a typical puzzle (they were measured on the first
        31), so a new puzzle may fall outside them (e.g. 2025-02-21: 58 words).
        Most must still fit, or the limits no longer describe the newspaper.
        Undercrossed words aren't checked: that limit (0) is our own rule, against
        ambiguous answers (גאז / ראפ), stricter than the newspaper on purpose."""
        patterns = newspaper_patterns()
        measured = {**P.NEWSPAPER_LIMITS, 'undercrossed': (0, float('inf'))}
        outside = [(name, P.limit_problems(p, measured)) for name, p in patterns if P.limit_problems(p, measured)]
        self.assertLessEqual(len(outside), len(patterns) // 10, outside)


if __name__ == '__main__':
    unittest.main()
