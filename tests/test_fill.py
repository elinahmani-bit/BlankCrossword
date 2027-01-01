"""Tests for generator/fill.py. Run: python3 -m unittest discover -s tests"""

import os
import random
import statistics
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))
from generator import fill as F  # noqa: E402
from generator import collection as C  # noqa: E402
from generator import pattern as P  # noqa: E402


def grid_words(rows):
    """Every word (run of 2+ letters) read straight from the solution rows,
    independently of the filler's own slot bookkeeping."""
    size = len(rows)
    lines = list(rows) + [''.join(rows[r][c] for r in range(size)) for c in range(size)]
    return [w for line in lines for w in line.split('.') if len(w) >= 2]


class TestWordList(unittest.TestCase):
    def setUp(self):
        self.wl = F.WordList([('אבג', 30), ('אבד', 40), ('גבג', 20), ('אב', 25), ('את', 60)])

    def test_ordered_by_priority(self):
        self.assertEqual(self.wl.words[3], ['אבד', 'אבג', 'גבג'])
        self.assertEqual(self.wl.words[2], ['את', 'אב'])
        self.assertEqual(self.wl.priorities[2], [60, 25])

    def test_from_answers(self):
        wl = F.WordList.from_answers(['יקב', 'גן', 'יקב'])
        self.assertEqual(sorted(wl.position), sorted(['גן', 'יקב']))
        self.assertEqual(set(wl.priorities[3] + wl.priorities[2]), {0})

    def test_candidates(self):
        def words(mask, n):
            return {self.wl.word(n, i) for i in range(len(self.wl.words[n])) if mask >> i & 1}
        self.assertEqual(words(self.wl.candidates(3, ['א', None, None]), 3), {'אבג', 'אבד'})
        self.assertEqual(words(self.wl.candidates(3, [None, 'ב', 'ג']), 3), {'אבג', 'גבג'})
        self.assertEqual(self.wl.candidates(3, ['ת', None, None]), 0)
        self.assertEqual(self.wl.candidates(7, [None] * 7), 0)

    def test_contains(self):
        self.assertIn('אבג', self.wl)
        self.assertNotIn('אבה', self.wl)


class TestSmallFill(unittest.TestCase):
    # 3x3, all letters: three row words and three column words
    PATTERN = P.from_strings(['___', '___', '___'])

    def test_symmetric_square_is_a_repeat(self):
        # The only fill is rows אבג / בדה / גהו, whose columns are the same three words
        wl = F.WordList([('אבג', 30), ('בדה', 30), ('גהו', 30)])
        self.assertIsNone(F.fill(self.PATTERN, wl, random.Random(1)))

    def test_fills_when_possible_and_words_unique(self):
        # Rows אבג / דהו / זחט; columns אדז / בהח / גוט
        wl = F.WordList([(w, 30) for w in ('אבג', 'דהו', 'זחט', 'אדז', 'בהח', 'גוט', 'אאא')])
        filled = F.fill(self.PATTERN, wl, random.Random(1))
        self.assertIsNotNone(filled)
        rows = F.solution_rows(self.PATTERN, filled)
        words = grid_words(rows)
        self.assertEqual(len(words), 6)
        self.assertEqual(len(set(words)), 6)
        self.assertTrue(all(w in wl for w in words))

    def test_impossible(self):
        wl = F.WordList([('אבג', 30), ('דהו', 30)])
        self.assertIsNone(F.fill(self.PATTERN, wl, random.Random(1)))


@unittest.skipUnless(os.path.exists(C.PATH), 'run tools/build-collection.py first')
class TestRealFill(unittest.TestCase):
    """Puzzles from the real collection: every row and column word is a
    collected answer, no word repeats, and it is fast."""

    @classmethod
    def setUpClass(cls):
        cls.wl = F.WordList.from_answers(C.grid_form(r['answer']) for r in C.read())
        cls.results, cls.times = [], []
        for seed in range(8):
            start = time.monotonic()
            cls.results.append(F.generate_filled(cls.wl, random.Random(seed)))
            cls.times.append(time.monotonic() - start)

    def test_every_word_in_list_and_unique(self):
        for pat, filled, _ in self.results:
            rows = F.solution_rows(pat, filled)
            words = grid_words(rows)
            self.assertEqual(len(words), len(P.slots(pat)))
            self.assertEqual([w for w in words if w not in self.wl], [])
            self.assertEqual(len(words), len(set(words)), rows)

    def test_grid_matches_pattern(self):
        for pat, filled, _ in self.results:
            rows = F.solution_rows(pat, filled)
            for r, row in enumerate(rows):
                for c, ch in enumerate(row):
                    self.assertEqual(ch == '.', pat[r][c])
                    self.assertTrue(ch == '.' or 'א' <= ch <= 'ת', ch)
            self.assertNotIn(None, [ch for row in rows for ch in row])

    def test_no_final_letters(self):
        for pat, filled, _ in self.results:
            self.assertFalse(set(''.join(F.solution_rows(pat, filled))) & set('םןץףך'))

    def test_fast(self):
        self.assertLess(statistics.median(self.times), 10)

    def test_puzzles_differ(self):
        grids = {tuple(F.solution_rows(pat, filled)) for pat, filled, _ in self.results}
        self.assertEqual(len(grids), len(self.results))

    def test_seed_is_reproducible(self):
        a = F.generate_filled(self.wl, random.Random(5))
        self.assertEqual(F.solution_rows(a[0], a[1]), F.solution_rows(self.results[5][0], self.results[5][1]))


if __name__ == '__main__':
    unittest.main()
