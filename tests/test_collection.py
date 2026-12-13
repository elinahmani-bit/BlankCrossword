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



class TestEditing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = self.dir.name
        self.path, self.removed, self.skipped = (os.path.join(d, n) for n in ('c.tsv', 'removed.tsv', 'skipped.tsv'))
        C.write([
            {'answer': 'חבל', 'clue': 'אזור', 'source': 'puzzle', 'where': '2025-01-03 א'},
            {'answer': 'חבל', 'clue': 'מיתר', 'source': 'puzzle', 'where': '2025-01-10 ב'},
            {'answer': 'שקט', 'clue': 'דממה', 'source': 'wikipedia', 'where': 'שקט'},
        ], self.path)
        self.kw = {'path': self.path, 'removed_path': self.removed, 'skipped_path': self.skipped}

    def tearDown(self):
        self.dir.cleanup()

    def pairs(self):
        return [(r['answer'], r['clue'], r['source']) for r in C.read(self.path)]

    def test_add(self):
        row = C.add(' שלום ', '  היפך  מלחמה ', self.path)
        self.assertEqual((row['answer'], row['clue'], row['source']), ('שלומ', 'היפך מלחמה', 'manual'))
        self.assertIn(('שלומ', 'היפך מלחמה', 'manual'), self.pairs())
        for answer, clue in (('שלום', 'היפך מלחמה'), ('ש', 'קצר'), ('abc', 'x'), ('שלום', ''),
                             ('שלום', 'א / ב'), ('שלום', 'א' * 101)):
            with self.assertRaises(C.EditError, msg=(answer, clue)):
                C.add(answer, clue, self.path)

    def test_edit_puzzle_row(self):
        row = C.edit('חבל', 'אזור', 'חבל', 'מחוז', **self.kw)
        self.assertEqual((row['clue'], row['source'], row['where']), ('מחוז', 'edited', '2025-01-03 א'))
        self.assertEqual(C.read_removed(self.removed), {('חבל', 'אזור')})
        with self.assertRaises(C.EditError):
            C.edit('חבל', 'מחוז', 'חבל', 'מיתר', **self.kw)       # that pair exists
        with self.assertRaises(C.EditError):
            C.edit('חבל', 'אין כזה', 'חבל', 'x', **self.kw)

    def test_edit_wikipedia_answer_is_remembered(self):
        C.edit('שקט', 'דממה', 'דממה', 'שקט מוחלט', **self.kw)
        self.assertIn(('דממה', 'שקט מוחלט', 'wikipedia'), self.pairs())
        from generator import wikipedia
        self.assertEqual(wikipedia.read_skipped(self.skipped), {'שקט'})

    def test_delete(self):
        self.assertEqual(C.delete('חבל', 'אזור', **self.kw), 1)
        self.assertEqual(C.delete('שקט', 'דממה', **self.kw), 0)
        self.assertEqual(self.pairs(), [('חבל', 'מיתר', 'puzzle')])
        self.assertEqual(C.read_removed(self.removed), {('חבל', 'אזור')})
        from generator import wikipedia
        self.assertEqual(wikipedia.read_skipped(self.skipped), {'שקט'})

    def test_rebuild_respects_edits(self):
        folder = os.path.join(self.dir.name, 'puzzles')
        os.mkdir(folder)
        with open(os.path.join(folder, '2025-01-03.json'), 'w', encoding='utf-8') as f:
            json.dump(puzzle([{'clue': 'אזור', 'answer': 'חבל'}, {'clue': 'מיתר', 'answer': 'חבל'},
                              {'clue': 'כלי', 'answer': 'סיר'}]), f, ensure_ascii=False)
        C.edit('חבל', 'אזור', 'חבל', 'מחוז', **self.kw)
        C.delete('חבל', 'מיתר', **self.kw)
        C.add('גן', 'מקום ירוק', self.path)
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build-collection.py'), '--puzzles', folder,
                        '--out', self.path, '--removed', self.removed], check=True, capture_output=True)
        self.assertEqual(sorted(self.pairs()), sorted([
            ('גנ', 'מקום ירוק', 'manual'), ('חבל', 'מחוז', 'edited'),
            ('סיר', 'כלי', 'puzzle'), ('שקט', 'דממה', 'wikipedia')]))

if __name__ == '__main__':
    unittest.main()
