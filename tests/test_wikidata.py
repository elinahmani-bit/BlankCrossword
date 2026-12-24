import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from generator import wikidata as WD  # noqa: E402


class TestFame(unittest.TestCase):
    def test_sitelinks_count_most(self):
        self.assertGreater(WD.fame(200, 0), WD.fame(40, 0))
        self.assertGreater(WD.fame(40, 500), WD.fame(40, 0))

    def test_frequency_only_nudges(self):
        # איפה: a town in Nigeria, and a very common word
        self.assertLess(WD.fame(44, 188832), WD.fame(200, 0))
        self.assertLessEqual(WD.fame(44, 10 ** 9) - WD.fame(44, 0), 1.0)


class TestRejected(unittest.TestCase):
    def test_reject_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'r.tsv')
            WD.reject('ביחאווה', 'ערים', path)
            WD.reject('הר מייקל', 'הרים', path)
            self.assertEqual(WD.read_rejected(path), {'ביחאווה': 'ערים', 'הרמייקל': 'הרים'})
            WD.unreject('הר מייקל', path)
            self.assertEqual(WD.read_rejected(path), {'ביחאווה': 'ערים'})


if __name__ == '__main__':
    unittest.main()
