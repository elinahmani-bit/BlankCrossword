"""Tests for generator/review.py: spelling suggestions for collection answers."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))

from generator import review as R  # noqa: E402


def rows(*answers):
    return [{'answer': a, 'clue': 'x', 'source': 'puzzle', 'where': ''} for a in answers]


class TestReview(unittest.TestCase):
    def test_title_forms(self):
        self.assertEqual(list(R.title_forms(['ג׳מייקה', 'קב_ונקי', 'צה"ל', 'שלום (שיר)', 'Rome', 'נש\'', 'שלום'])),
                         [('גמייקה', "ג'מייקה"), ('קבונקי', 'קב ונקי'), ('צהל', 'צה"ל'), ('שלומ', 'שלום'),
                          ('שלומ', 'שלום')])

    def test_suggest(self):
        freq = {'קב': 200, 'ונקי': 400, 'משך': 2000, 'ידו': 3000, 'שלום': 9000, 'ג\'יפ': 0, 'טרמפ': 300}
        titles = {'גמייקה': ["ג'מייקה"], 'קבונקי': ['קב ונקי'], 'גד': ["ג'ד"], 'שלומ': ['של ום']}
        plain = {'אבירם', 'טריף'}
        got = R.suggest(rows('גמייקה', 'קבונקי', 'גד', 'שלום', 'משכידו', 'אבירם', 'טרמף', 'טריף', "ג'מייקה"),
                        freq, titles, plain, split_counts={'משך ידו': 20})
        self.assertEqual([(i['answer'], i['suggestion'], i['reason']) for i in got], [
            ('גמייקה', "ג'מייקה", 'title'),
            ('קבונקי', 'קב ונקי', 'title'),
            ('משכידו', 'משך ידו', 'split'),      # in Wikipedia's text often enough
            ('טרמף', 'טרמפ', 'pe'),              # common with a regular פ
        ])   # not: גד (short), שלום (a common word), אבירם / טריף (titles as they are), ג'מייקה (written)

    def test_split_needs_wikipedia(self):
        freq = {'משך': 2000, 'ידו': 3000}
        self.assertEqual(R.suggest(rows('משכידו'), freq, {}, split_counts={'משך ידו': 2}), [])
        self.assertEqual(len(R.suggest(rows('משכידו'), freq, {}, split_counts=None)), 1)   # a candidate to count

    def test_dismissed_and_current(self):
        with tempfile.TemporaryDirectory() as d:
            s, dis = os.path.join(d, 's.tsv'), os.path.join(d, 'd.tsv')
            R.write_suggestions([{'answer': 'גמייקה', 'suggestion': "ג'מייקה", 'reason': 'title'},
                                 {'answer': 'קבונקי', 'suggestion': 'קב ונקי', 'reason': 'title'},
                                 {'answer': 'גונגל', 'suggestion': "ג'ונגל", 'reason': 'title'}], s)
            R.dismiss('קבונקי', 'קב ונקי', dis)
            # קבונקי dismissed; גונגל no longer in the collection (applied)
            self.assertEqual(R.current(rows('גמייקה', 'קבונקי', "ג'ונגל"), s, dis),
                             {'גמייקה': {'suggestion': "ג'מייקה", 'reason': R.REASONS['title']}})
            self.assertEqual(R.suggest(rows('קבונקי'), {}, {'קבונקי': ['קב ונקי']}, dismissed=R.read_dismissed(dis)), [])


if __name__ == '__main__':
    unittest.main()
