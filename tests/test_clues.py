"""Tests for generator/clues.py. Run: python3 -m unittest discover -s tests"""

import json
import os
import random
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from generator import clues as C  # noqa: E402
from generator import collection  # noqa: E402
from generator import fill as F  # noqa: E402
from generator.pattern import Slot  # noqa: E402


def slot(kind, line, start, word):
    cells = tuple((line, start + i) if kind == 'row' else (start + i, line) for i in range(len(word)))
    return Slot(kind, line, start, len(word), cells)


class TestPickClues(unittest.TestCase):
    ROWS = [
        {'answer': 'יקב', 'clue': 'מקום ייצור יין'},
        {'answer': 'חבל', 'clue': 'אזור'},
        {'answer': 'חבל', 'clue': 'מיתר'},
        {'answer': 'חבל', 'clue': 'מיתר'},                       # repeated
        {'answer': 'גנ', 'clue': 'סוג ב. של'},                   # looks like a line label
        {'answer': 'גנ', 'clue': 'מקום ירוק'},
        {'answer': 'עמ', 'clue': 'סעיף 3. בחוק'},                # its only clue
    ]

    def test_clue_index(self):
        index = C.clue_index(self.ROWS)
        self.assertEqual(index['חבל'], ['אזור', 'מיתר'])
        self.assertEqual(index['יקב'], ['מקום ייצור יין'])

    def test_pick(self):
        index = C.clue_index(self.ROWS)
        filled = {slot('row', 0, 0, 'יקב'): 'יקב', slot('row', 1, 0, 'חבל'): 'חבל',
                  slot('col', 5, 0, 'גנ'): 'גנ', slot('col', 7, 0, 'עמ'): 'עמ',
                  slot('col', 9, 0, 'אבג'): 'אבג'}
        seen = set()
        for seed in range(30):
            clues = C.pick_clues(filled, index, random.Random(seed))
            self.assertEqual(clues[slot('row', 0, 0, 'יקב')], 'מקום ייצור יין')
            self.assertEqual(clues[slot('col', 5, 0, 'גנ')], 'מקום ירוק')        # the label-like one is avoided
            self.assertEqual(clues[slot('col', 7, 0, 'עמ')], 'סעיף 3. בחוק')     # ...unless it is the only one
            self.assertEqual(clues[slot('col', 9, 0, 'אבג')], '')                # not in the collection
            seen.add(clues[slot('row', 1, 0, 'חבל')])
        self.assertEqual(seen, {'אזור', 'מיתר'})                                 # either clue, at random

    def test_same_seed_same_clues(self):
        index = C.clue_index(self.ROWS)
        filled = {slot('row', 1, 0, 'חבל'): 'חבל'}
        self.assertEqual(C.pick_clues(filled, index, random.Random(4)), C.pick_clues(filled, index, random.Random(4)))


class TestSources(unittest.TestCase):
    def test_labels_dont_give_the_answer(self):
        label = lambda **r: C.source_label(r)
        self.assertEqual(label(source='puzzle', where='2025-07-11 ח'), 'תשבץ 2025-07-11')
        self.assertEqual(label(source='wikidata', where='ויקינתונים: נהרות · נחל דן'), 'ויקינתונים · נהרות')
        self.assertEqual(label(source='wikipedia', where='אדן'), 'ויקיפדיה')
        self.assertEqual(label(source='manual', where='נוסף 2026-12-24'), 'נוסף ידנית')

    def test_keyed_by_line_and_order(self):
        rows = [{'answer': 'חבל', 'clue': 'אזור', 'source': 'puzzle', 'where': '2025-03-07 4'},
                {'answer': 'חבל', 'clue': 'אזור', 'source': 'manual', 'where': 'נוסף'},      # first one wins
                {'answer': 'יקב', 'clue': 'מקום ייצור יין', 'source': 'wikipedia', 'where': 'יקב'}]
        filled = {slot('row', 0, 0, 'חבל'): 'חבל', slot('row', 0, 5, 'יקב'): 'יקב', slot('col', 2, 0, 'אבג'): 'אבג'}
        clues = {s: ('אזור' if w == 'חבל' else 'מקום ייצור יין' if w == 'יקב' else '') for s, w in filled.items()}
        self.assertEqual(C.clue_sources(filled, clues, C.source_index(rows)),
                         {'row|0|0': 'תשבץ 2025-03-07', 'row|0|1': 'ויקיפדיה'})


class TestShapes(unittest.TestCase):
    def test_shape(self):
        for answer, shape in (('דודו', '4'), ('קב ונקי', '2,4'), ('בן-גוריון', '2-6'), ('צה"ל', '3'),
                              ("ג'מייקה", '6'), ('תל אביב-יפו', '2,4-3'), ('בן - גוריון', '2-6')):
            self.assertEqual(C.shape(answer), shape, answer)

    def test_clue_shapes(self):
        rows = [{'answer': 'קב ונקי', 'clue': 'עשיר', 'source': 'puzzle', 'where': 'x'}]
        filled = {slot('row', 0, 0, 'קבונקי'): 'קבונקי', slot('row', 0, 7, 'אבג'): 'אבג'}
        clues = {s: ('עשיר' if w == 'קבונקי' else 'לא באוסף') for s, w in filled.items()}
        self.assertEqual(C.clue_shapes(filled, clues, C.written_index(rows)), {'row|0|0': '2,4', 'row|0|1': '3'})


class TestDefinitionsText(unittest.TestCase):
    def test_layout(self):
        clues = {
            slot('row', 0, 4, 'יקב'): 'מקום ייצור יין',
            slot('row', 0, 0, 'שבת'): 'יום המנוחה',
            slot('col', 11, 0, 'את'): 'כלי חפירה',
        }
        self.assertEqual(C.definitions_text(clues),
                         'אופקי:\nא. יום המנוחה / מקום ייצור יין\n\nאנכי:\n12. כלי חפירה\n')

    def test_with_final(self):
        self.assertEqual(C.with_final('שלומ'), 'שלום')
        self.assertEqual(C.with_final('יקב'), 'יקב')


@unittest.skipUnless(shutil.which('node') and os.path.exists(collection.PATH),
                     'needs node and data/collection.tsv')
class TestParserRoundTrip(unittest.TestCase):
    """The app's parser (definitions.js) reads back exactly the real clues of generated puzzles."""

    def test_generated_puzzles(self):
        rows = collection.read()
        wl, index = F.WordList.from_answers(collection.grid_form(r['answer']) for r in rows), C.clue_index(rows)
        for seed in range(5):
            rng = random.Random(seed)
            pat, filled, _ = F.generate_filled(wl, rng)
            clues = C.pick_clues(filled, index, rng)
            self.assertTrue(all(clues.values()))
            text = C.definitions_text(clues)
            parsed = json.loads(subprocess.run(
                ['node', '-e', 'const {parseDefinitions}=require("./puzzle/definitions.js");'
                 'let t="";process.stdin.on("data",d=>t+=d).on("end",()=>'
                 'console.log(JSON.stringify(parseDefinitions(t))))'],
                input=text, capture_output=True, text=True, cwd=ROOT, check=True).stdout)
            for kind, key in (('row', 'rows'), ('col', 'cols')):
                for line in range(12):
                    expected = [clues[s] for s in C.ordered_slots(clues) if s.kind == kind and s.line == line]
                    entry = parsed[key][line]
                    self.assertFalse(entry['missing'], (seed, kind, line))
                    self.assertEqual(entry['clues'], expected, (seed, kind, line))


if __name__ == '__main__':
    unittest.main()
