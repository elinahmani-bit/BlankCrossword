"""Tests for generator/blocklists.py. Run: python3 -m unittest discover -s tests"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))
from generator import blocklists as B  # noqa: E402
from generator import fill as F  # noqa: E402


class TestBlocklists(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'list')

    def tearDown(self):
        self.dir.cleanup()

    def write(self, text):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(text)

    def test_read(self):
        self.write('# comment\n\nשלום\nבית   # a note\nבת ים\nx\n')
        words, problems = B.read(self.path)
        self.assertEqual(words, {'שלומ', 'בית'})                  # final letters normalized
        self.assertEqual(problems, [(5, 'בת ים'), (6, 'x')])

    def test_missing_file(self):
        self.assertEqual(B.read(self.path), (set(), []))

    def test_append(self):
        self.assertTrue(B.append('שלום', 'note', path=self.path))   # creates the file
        self.assertFalse(B.append('שלומ', path=self.path))          # already listed (either final form)
        self.write(open(self.path, encoding='utf-8').read() + 'בית')   # last line without a newline
        self.assertTrue(B.append('גן', path=self.path))
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual(f.read(), 'שלומ   # note\nבית\nגנ\n')
        with self.assertRaises(ValueError):
            B.append('a', path=self.path)


class TestRemove(unittest.TestCase):
    def test_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'list')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('# header\nשלום   # a note\nגן\n')
            self.assertTrue(B.remove('שלומ', path))
            self.assertFalse(B.remove('שלום', path))
            self.assertFalse(B.remove('x', path))
            with open(path, encoding='utf-8') as f:
                self.assertEqual(f.read(), '# header\nגן\n')


class TestWordListRemove(unittest.TestCase):
    def test_removed_word_is_never_a_candidate(self):
        wl = F.WordList([('אבג', 30), ('אבד', 20)])
        self.assertTrue(wl.remove('אבג'))
        self.assertFalse(wl.remove('אבג'))
        self.assertNotIn('אבג', wl)
        mask = wl.candidates(3, ['א', None, None])
        self.assertEqual([wl.word(3, i) for i in range(2) if mask >> i & 1], ['אבד'])


if __name__ == '__main__':
    unittest.main()
