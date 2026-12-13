"""Tests for generator/collection.py and tools/build-collection.py.
Run: python3 -m unittest discover -s tests"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generator import collection as C  # noqa: E402


def puzzle(words, **extra):
    return {'version': 2, 'horizontal': [{'label': 'א', 'words': words}], 'vertical': [], **extra}


class TestCollection(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.folder = self.dir.name

    def tearDown(self):
        self.dir.cleanup()

    def save(self, name, data):
        with open(os.path.join(self.folder, name), 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False)

    def test_solved_pairs(self):
        self.save('2025-01-03.json', puzzle([
            {'clue': 'מקום ייצור יין', 'answer': 'יקב'},
            {'clue': 'ים  בצפון', 'answer': 'ים'},          # final letter, extra space in the clue
            {'clue': 'לא פתור', 'answer': 'ש_ת'},           # unfinished
            {'clue': '', 'answer': 'גן'},                    # no clue
            {'clue': 'בלי תשובה', 'answer': ''},
        ]))
        self.save('generated-2026-01-01-5.json', puzzle([{'clue': 'הגדרת AI', 'answer': 'אור'}], solution=['.'] * 12))
        self.save('notes.json', {'not': 'a puzzle'})
        with open(os.path.join(self.folder, 'broken.json'), 'w') as f:
            f.write('{bad')
        self.assertEqual(C.solved_pairs(self.folder), [
            ('יקב', 'מקום ייצור יין', '2025-01-03 א'),
            ('ימ', 'ים בצפון', '2025-01-03 א'),
        ])

    def test_build_and_read(self):
        word = {'clue': 'מקום ייצור יין', 'answer': 'יקב'}
        self.save('2025-01-03.json', puzzle([word, {'clue': 'אזור', 'answer': 'חבל'}]))
        self.save('2025-01-10.json', puzzle([word, {'clue': 'מיתר', 'answer': 'חבל'}]))   # repeated pair
        out = os.path.join(self.folder, 'collection.tsv')
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build-collection.py'),
                        '--puzzles', self.folder, '--out', out], check=True, capture_output=True)
        rows = C.read(out)
        self.assertEqual([(r['answer'], r['clue'], r['where']) for r in rows], [
            ('חבל', 'אזור', '2025-01-03 א'),
            ('חבל', 'מיתר', '2025-01-10 א'),
            ('יקב', 'מקום ייצור יין', '2025-01-03 א'),       # kept once, with the first puzzle
        ])
        self.assertTrue(all(r['source'] == 'puzzle' for r in rows))

    def test_rebuild_keeps_other_sources(self):
        self.save('2025-01-03.json', puzzle([{'clue': 'אזור', 'answer': 'חבל'}]))
        out = os.path.join(self.folder, 'collection.tsv')
        C.write([{'answer': 'שקט', 'clue': 'דממה', 'source': 'wikipedia', 'where': 'שקט'},
                 {'answer': 'ישנ', 'clue': 'מחוק', 'source': 'puzzle', 'where': 'old'}], out)
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build-collection.py'),
                        '--puzzles', self.folder, '--out', out], check=True, capture_output=True)
        self.assertEqual([(r['answer'], r['source']) for r in C.read(out)],
                         [('חבל', 'puzzle'), ('שקט', 'wikipedia')])     # old puzzle rows are rebuilt


if __name__ == '__main__':
    unittest.main()
