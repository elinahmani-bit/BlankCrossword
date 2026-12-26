"""Tests for generator/wikipedia.py (fake Claude). Run: python3 -m unittest discover -s tests"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generator import wikipedia as W  # noqa: E402

CAT = W.CATEGORY


def row(word, definition, grid=None, category=CAT):
    return {'Word': word, 'Grid_Format': grid or word, 'Category': category, 'Definition': definition}


class TestSelect(unittest.TestCase):
    ROWS = [
        row('שלום', 'מצב של היעדר מלחמה', grid='שלומ'),
        row('ספר', 'טקסט מודפס שדפיו כרוכים'),
        row('ספר', 'כפילות'),                                   # the same answer again
        row('מראה', 'מראָה היא התקן המחזיר אור'),                # niqqud
        row('כהן', 'קטגוריה:שמות משפחה'),                        # stub
        row('לוי', 'שם משפחה עברי'),                             # a surname
        row('איתן גל', 'חייל', grid='איתנגל'),                   # two words
        row('גן', 'שטח מעובד'),                                  # too short
        row('נדיר', 'מילה שאינה ברשימת השכיחות'),                # not in the frequency list
        row('יין', 'משקה', category='אישים'),                    # another category
        row('חבל', 'אזור'),                                      # excluded below
    ]
    FREQ = {'שלום': 900, 'ספר': 500, 'מראה': 300, 'כהן': 999, 'לוי': 999, 'גן': 999, 'יין': 999, 'חבל': 999}

    def test_category_spelling(self):
        rows = [{'Category': 'טבע, מדע ורפואה'}, {'Category': 'אישים'}]
        for name in ('טבע, מדע ורפואה', 'טבע מדע ורפואה', 'טבע_מדע_ורפואה'):
            self.assertEqual(W.resolve_category(rows, name)[0], 'טבע, מדע ורפואה')
        self.assertEqual(W.resolve_category(rows, 'טבע'), (None, ['אישים', 'טבע, מדע ורפואה']))

    def test_select(self):
        picked = W.select(self.ROWS, 10, self.FREQ, exclude={'חבל'})
        self.assertEqual([(e['answer'], e['title'], e['definition']) for e in picked], [
            ('שלומ', 'שלום', 'מצב של היעדר מלחמה'),
            ('ספר', 'ספר', 'טקסט מודפס שדפיו כרוכים'),
            ('מראה', 'מראה', 'מראה היא התקן המחזיר אור'),
        ])

    def test_count_takes_the_most_common(self):
        self.assertEqual([e['answer'] for e in W.select(self.ROWS, 2, self.FREQ, {'חבל'})], ['שלומ', 'ספר'])


class TestShorten(unittest.TestCase):
    def test_accept_reject_and_checks(self):
        entries = [{'answer': a, 'title': a, 'definition': 'הגדרה'} for a in ('שקט', 'דולר', 'חצי', 'בגלל', 'משחק', 'רוב')]
        replies = [
            {'id': 0, 'keep': True, 'clue': 'דממה', 'reason': ''},
            {'id': 1, 'keep': True, 'clue': 'מטבע אמריקאי', 'reason': ''},
            {'id': 2, 'keep': True, 'clue': 'מחצית', 'reason': ''},                # contains the answer
            {'id': 3, 'keep': False, 'clue': '', 'reason': 'title of a magazine'},
            {'id': 4, 'keep': True, 'clue': 'שעשוע / בידור', 'reason': ''},        # slash
            # no reply for id 5
        ]
        calls = []

        def run(system, user, schema):
            calls.append(user)
            return {'items': replies}, 0.1

        accepted, rejected, cost = W.shorten(entries, run, examples=[{'answer': 'יקב', 'clue': 'מקום ייצור יין'}],
                                             log=lambda m: None)
        self.assertEqual([(e['answer'], c) for e, c in accepted], [('שקט', 'דממה'), ('דולר', 'מטבע אמריקאי')])
        self.assertEqual([e['answer'] for e, _ in rejected], ['חצי', 'בגלל', 'משחק'])
        self.assertIn('title of a magazine', rejected[1][1])
        self.assertAlmostEqual(cost, 0.1)
        self.assertIn('יקב — מקום ייצור יין', calls[0])
        self.assertIn('5. רוב — הגדרה', calls[0])

    def test_batches(self):
        entries = [{'answer': f'א{"ב" * i}', 'title': 'x', 'definition': 'y'} for i in range(2, 7)]
        sizes = []

        def run(system, user, schema):
            sizes.append(user.count(' — y'))
            return {'items': []}, 0

        W.shorten(entries, run, batch=2, log=lambda m: None)
        self.assertEqual(sizes, [2, 2, 1])


class TestSkipped(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'skipped.tsv')
            self.assertEqual(W.read_skipped(path), set())
            W.append_skipped([('הארצ', 'שם של עיתון', 'הארץ')], path)
            W.append_skipped([('ואנ', 'no\tmeaning\n', 'ואן')], path)
            self.assertEqual(W.read_skipped(path), {'הארצ', 'ואנ'})
            self.assertLessEqual({'יקב', 'הארצ', 'ואנ'}, W.excluded([{'answer': 'יקב'}], path))


if __name__ == '__main__':
    unittest.main()
