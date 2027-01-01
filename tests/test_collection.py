"""Tests for generator/collection.py and tools/build-collection.py.
Run: python3 -m unittest discover -s tests"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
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

    def test_puzzle_files(self):
        self.save('2025-01-03.json', puzzle([
            {'clue': 'מקום ייצור יין', 'answer': 'יקב'},
            {'clue': 'ים  בצפון', 'answer': 'ים'},          # final letter, extra space in the clue
            {'clue': 'לא פתור', 'answer': 'ש_ת'},           # unfinished
            {'clue': '', 'answer': 'גן'},                    # no clue
        ]))
        self.save('generated-2026-01-01-5.json', puzzle([{'clue': 'הגדרת AI', 'answer': 'אור'}], solution=['.'] * 12))
        self.save('notes.json', {'not': 'a puzzle'})
        with open(os.path.join(self.folder, 'broken.json'), 'w') as f:
            f.write('{bad')
        self.assertEqual(C.puzzle_files(self.folder), [{'name': '2025-01-03', 'unsolved': 2, 'pairs': [
            ('יקב', 'מקום ייצור יין', '2025-01-03 א'),
            ('ים', 'ים בצפון', '2025-01-03 א'),
        ]}])

    def test_answers_replace_the_grid_answer(self):
        # Set with Ctrl+E in the app: a fuller spelling, or more answers to one clue
        self.save('2025-01-03.json', puzzle([
            {'clue': 'ציור בצבעי מים', 'answer': 'אקורל', 'answers': ['אקוורל']},
            {'clue': 'התנגד למנהיגותו של משה', 'answer': 'אבירמ', 'answers': ['אבירם', 'דתנ', 'קורח', 'דתן']},
            {'clue': 'עיר באיטליה', 'answer': '_____', 'answers': ['רומא']},   # grid unfinished
            {'clue': 'מין כובע', 'answer': 'ברט', 'answers': []},                # empty list = the grid
            {'clue': 'מועט אבל משובח', 'answer': 'קבונקי', 'answers': ['קב  ונקי']},   # as written
            {'clue': 'אי בים הקריבי', 'answer': 'גמייקה', 'answers': ['ג׳מייקה', 'x']},  # an invalid one is left out
            {'clue': 'אדמה', 'answer': 'עפר'},                                  # a final letter added
        ]))
        self.assertEqual(C.puzzle_files(self.folder)[0], {'name': '2025-01-03', 'unsolved': 0, 'pairs': [
            ('אקוורל', 'ציור בצבעי מים', '2025-01-03 א'),
            ('אבירם', 'התנגד למנהיגותו של משה', '2025-01-03 א'),
            ('דתן', 'התנגד למנהיגותו של משה', '2025-01-03 א'),
            ('קורח', 'התנגד למנהיגותו של משה', '2025-01-03 א'),
            ('רומא', 'עיר באיטליה', '2025-01-03 א'),
            ('ברט', 'מין כובע', '2025-01-03 א'),
            ('קב ונקי', 'מועט אבל משובח', '2025-01-03 א'),
            ("ג'מייקה", 'אי בים הקריבי', '2025-01-03 א'),
            ('עפר', 'אדמה', '2025-01-03 א'),
        ]})

    def test_written_and_grid_forms(self):
        for text, written, grid in (('קב ונקי', 'קב ונקי', 'קבונקי'), ('אבירמ', 'אבירם', 'אבירמ'),
                                    ('ג׳מייקה', "ג'מייקה", 'גמייקה'), ('צה״ל', 'צה"ל', 'צהל'),
                                    ('תל - אביב', 'תל-אביב', 'תלאביב'), (' קב   ונקי ', 'קב ונקי', 'קבונקי'),
                                    ("ג'יפ", "ג'יפ", 'גיפ'), ('a', '', ''), ('א', '', ''), ('-אב', '', ''),
                                    ("'אב", '', '')):
            self.assertEqual((C.written_form(text), C.grid_form(C.written_form(text))), (written, grid), text)

    def run_import(self, *extra):
        out = subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'build-collection.py'),
                              '--puzzles', self.folder, '--out', self.out, '--imported', self.imported, *extra],
                             check=True, capture_output=True, text=True).stdout
        return out, [(r['answer'], r['clue'], r['source'], r['where']) for r in C.read(self.out)]

    def test_import_once(self):
        self.out, self.imported = os.path.join(self.folder, 'c.tsv'), os.path.join(self.folder, 'imported')
        word = {'clue': 'מקום ייצור יין', 'answer': 'יקב'}
        self.save('2025-01-03.json', puzzle([word, {'clue': 'אזור', 'answer': 'חבל'}]))
        self.save('2025-01-10.json', puzzle([word, {'clue': 'מיתר', 'answer': 'חבל'}]))   # a repeated pair
        self.save('2025-01-17.json', puzzle([{'clue': 'כלי', 'answer': 'סיר'}, {'clue': 'עוד לא', 'answer': 'ש_'}]))
        out, rows = self.run_import()
        self.assertEqual(rows, [
            ('חבל', 'אזור', 'puzzle', '2025-01-03 א'),
            ('חבל', 'מיתר', 'puzzle', '2025-01-10 א'),
            ('יקב', 'מקום ייצור יין', 'puzzle', '2025-01-03 א'),     # once, from the first puzzle
        ])
        self.assertIn('imported 2025-01-10: 1 new pairs', out)
        self.assertIn('waiting: 2025-01-17 has 1 unsolved words', out)
        self.assertEqual(C.read_imported(self.imported), {'2025-01-03', '2025-01-10'})

        # Edits and deletions in the collection are not undone by later imports
        C.edit('חבל', 'אזור', 'חבל', 'מחוז', path=self.out)
        C.delete('יקב', 'מקום ייצור יין', path=self.out)
        self.save('2025-01-24.json', puzzle([{'clue': 'צבע', 'answer': 'אדום'}]))
        out, rows = self.run_import()
        self.assertEqual([r[:2] for r in rows], [('חבל', 'מחוז'), ('חבל', 'מיתר'), ('אדום', 'צבע')])
        self.assertEqual(self.run_import()[0].splitlines()[0], 'no new puzzles to import')

        # The unfinished one, on request: its solved words only
        out, rows = self.run_import('--include-unfinished')
        self.assertIn(('סיר', 'כלי', 'puzzle', '2025-01-17 א'), rows)
        self.assertIn('2025-01-17', C.read_imported(self.imported))


class TestEditing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = self.dir.name
        self.path, self.skipped = os.path.join(d, 'c.tsv'), os.path.join(d, 'skipped.tsv')
        C.write([
            {'answer': 'חבל', 'clue': 'אזור', 'source': 'puzzle', 'where': '2025-01-03 א'},
            {'answer': 'חבל', 'clue': 'מיתר', 'source': 'puzzle', 'where': '2025-01-10 ב'},
            {'answer': 'שקט', 'clue': 'דממה', 'source': 'wikipedia', 'where': 'שקט'},
        ], self.path)
        self.kw = {'path': self.path, 'skipped_path': self.skipped}

    def tearDown(self):
        self.dir.cleanup()

    def pairs(self):
        return [(r['answer'], r['clue'], r['source']) for r in C.read(self.path)]

    def test_write_keeps_a_normal_mode(self):
        os.chmod(self.path, 0o644)
        C.add('גן', 'מקום ירוק', self.path)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o644)

    def test_add(self):
        row = C.add(' שלום ', '  היפך  מלחמה ', self.path)
        self.assertEqual((row['answer'], row['clue'], row['source']), ('שלום', 'היפך מלחמה', 'manual'))
        self.assertIn(('שלום', 'היפך מלחמה', 'manual'), self.pairs())
        self.assertEqual(C.add('קב ונקי', 'מועט אבל משובח', self.path)['answer'], 'קב ונקי')
        for answer, clue in (('שלום', 'היפך מלחמה'), ('שלומ', 'היפך מלחמה'), ('של ום', 'היפך מלחמה'),  # same grid form
                             ('ש', 'קצר'), ('abc', 'x'), ('שלום', ''), ('שלום', 'א / ב'), ('שלום', 'א' * 101),
                             ('אבגדהוזחטיכלמ', 'ארוך')):
            with self.assertRaises(C.EditError, msg=(answer, clue)):
                C.add(answer, clue, self.path)

    def test_add_many(self):
        added, existing = C.add_many('גאז,  בלוז , גאז,', 'סוג מוזיקה', self.path)
        self.assertEqual([r['answer'] for r in added], ['גאז', 'בלוז'])
        self.assertEqual(existing, [])
        self.assertIn(('בלוז', 'סוג מוזיקה', 'manual'), self.pairs())
        # Already there: skipped and reported; the new one is added
        added, existing = C.add_many('בלוז, רוק', 'סוג מוזיקה', self.path)
        self.assertEqual(([r['answer'] for r in added], existing), (['רוק'], ['בלוז']))
        with self.assertRaises(C.EditError):
            C.add_many('גאז, בלוז', 'סוג מוזיקה', self.path)      # all there
        before = self.pairs()
        with self.assertRaises(C.EditError):
            C.add_many('סול, x', 'סוג מוזיקה', self.path)          # one invalid: nothing added
        with self.assertRaises(C.EditError):
            C.add_many(' , ', 'סוג מוזיקה', self.path)
        self.assertEqual(self.pairs(), before)

    def test_edit(self):
        row, respelled = C.edit('חבל', 'אזור', 'חבל', 'מחוז', **self.kw)
        self.assertEqual((row['clue'], row['source'], row['where'], respelled), ('מחוז', 'puzzle', '2025-01-03 א', 0))
        with self.assertRaises(C.EditError):
            C.edit('חבל', 'מחוז', 'חבל', 'מיתר', **self.kw)       # that pair exists
        with self.assertRaises(C.EditError):
            C.edit('חבל', 'אין כזה', 'חבל', 'x', **self.kw)
        self.assertFalse(os.path.exists(self.skipped))

    def test_respell(self):
        # A new spelling of the same answer (same clue) applies to all its pairs
        row, respelled = C.edit('חבל', 'אזור', 'ח-בל', 'אזור', **self.kw)
        self.assertEqual((row['answer'], respelled), ('ח-בל', 1))
        self.assertEqual(self.pairs()[:2], [('ח-בל', 'אזור', 'puzzle'), ('ח-בל', 'מיתר', 'puzzle')])
        self.assertEqual(C.respell('ח-בל', 'חבל', self.path), 2)
        with self.assertRaises(C.EditError):
            C.respell('חבל', 'חבר', self.path)            # other letters
        with self.assertRaises(C.EditError):
            C.respell('אין', 'אין', self.path)
        C.edit('שקט', 'דממה', "ש'קט", 'דממה', **self.kw)     # a Wikipedia word respelled is not forgotten
        self.assertFalse(os.path.exists(self.skipped))

    def test_edit_wikipedia_answer_is_remembered(self):
        C.edit('שקט', 'דממה', 'דממה', 'שקט מוחלט', **self.kw)
        self.assertIn(('דממה', 'שקט מוחלט', 'wikipedia'), self.pairs())
        from generator import wikipedia
        self.assertEqual(wikipedia.read_skipped(self.skipped), {'שקט'})

    def test_delete(self):
        self.assertEqual(C.delete('חבל', 'אזור', **self.kw), 1)
        self.assertEqual(C.delete('שקט', 'דממה', **self.kw), 0)
        self.assertEqual(self.pairs(), [('חבל', 'מיתר', 'puzzle')])
        from generator import wikipedia
        self.assertEqual(wikipedia.read_skipped(self.skipped), {'שקט'})

if __name__ == '__main__':
    unittest.main()
