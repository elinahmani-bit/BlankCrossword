import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))
from generator import wikidata as WD  # noqa: E402


class TestFame(unittest.TestCase):
    def test_sitelinks_count_most(self):
        self.assertGreater(WD.fame(200, 0), WD.fame(40, 0))
        self.assertGreater(WD.fame(40, 500), WD.fame(40, 0))

    def test_frequency_only_nudges(self):
        # איפה: a town in Nigeria, and a very common word
        self.assertLess(WD.fame(44, 188832), WD.fame(200, 0))
        self.assertLessEqual(WD.fame(44, 10 ** 9) - WD.fame(44, 0), 1.0)

    def test_israel_bonus(self):
        # הר כחל: 2 sitelinks, but a Hebrew solver knows it
        self.assertEqual(WD.fame(2, 0, israel=True) - WD.fame(2, 0), WD.ISRAEL_BONUS)

    def test_israel_flag_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'c.tsv')
            WD.write_candidates([{'word': 'הר כחל', 'category': 'הרים', 'description': 'הר בחרמון',
                                  'sitelinks': 2, 'freq': 0, 'israel': '1'}], path)
            WD.write_candidates(WD.read_candidates(path), path)   # --only keeps the other categories' rows
            self.assertIs(WD.read_candidates(path)[0]['israel'], True)


class TestRejected(unittest.TestCase):
    def test_reject_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'r.tsv')
            WD.reject('ביחאווה', 'ערים', path)
            WD.reject('הר מייקל', 'הרים', path)
            self.assertEqual(WD.read_rejected(path), {'ביחאווה': 'ערים', 'הרמייקל': 'הרים'})
            WD.unreject('הר מייקל', path)
            self.assertEqual(WD.read_rejected(path), {'ביחאווה': 'ערים'})


class TestStatus(unittest.TestCase):
    def test_added_only_for_its_own_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            cand, rej = os.path.join(tmp, 'c.tsv'), os.path.join(tmp, 'r.tsv')
            WD.write_candidates([
                {'word': 'קניה', 'category': 'מדינות', 'description': 'מדינה במזרח אפריקה', 'sitelinks': 300, 'freq': 0},
                {'word': 'קניה', 'category': 'ערים', 'description': 'עיר בבוטסואנה', 'sitelinks': 20, 'freq': 0},
                {'word': 'קלוד מונה', 'answer': 'מונה', 'category': 'ציירים', 'description': 'צייר צרפתי', 'sitelinks': 200, 'freq': 0},
                {'word': 'מונה', 'category': 'איים', 'description': 'אי בדנמרק', 'sitelinks': 40, 'freq': 0},
                {'word': 'קוק', 'category': 'מלחינים', 'description': 'זמר אמריקאי', 'sitelinks': 30, 'freq': 0},
            ], cand)
            rows = [
                {'answer': 'קניה', 'clue': 'מדינה באפריקה', 'source': 'wikidata', 'where': 'ויקינתונים: מדינות'},
                {'answer': 'מונה', 'clue': 'צייר צרפתי', 'source': 'wikidata', 'where': 'ויקינתונים: ציירים · קלוד מונה'},
                {'answer': 'קוק', 'clue': 'ההר הגבוה בניו זילנד', 'source': 'puzzle', 'where': 'x'},
            ]
            got = {(c['word'], c['category']): (c['status'], [p['own'] for p in c['pairs']])
                   for c in WD.candidates(rows, cand, rej)}
            self.assertEqual(got, {
                ('קניה', 'מדינות'): ('added', [True]),
                ('קניה', 'ערים'): ('open', [False]),        # the same name, another category
                ('קלוד מונה', 'ציירים'): ('added', [True]),
                ('מונה', 'איים'): ('open', [False]),        # the same answer, another item
                ('קוק', 'מלחינים'): ('open', [False]),      # another meaning, from a puzzle
            })


class TestGenericFirst(unittest.TestCase):
    def test_generic_before_its_variants(self):
        items = [{'category': 'עופות', 'word': w, 'fame': f} for w, f in
                 (('חסידה לבנה', 6.8), ('חסידה', 5.9), ('חסידה שחורה', 6.6), ('נשר', 6.0))]
        items += [{'category': 'ערים', 'word': w, 'fame': f} for w, f in (('באר שבע', 8.6), ('באר', 4.0))]
        WD.rank_generic_first(items)
        got = {i['word']: (i['fame'], i['variants']) for i in items}
        self.assertEqual(got['חסידה'], (6.81, 2))           # just above the best-known variant
        self.assertEqual(got['חסידה לבנה'], (6.8, 0))
        self.assertEqual(got['נשר'], (6.0, 0))
        self.assertEqual(got['באר'], (4.0, 0))              # places: a coincidence, not a generic


if __name__ == '__main__':
    unittest.main()
