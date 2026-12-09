"""Tests for generator/clues.py, with a fake Claude (no real calls).
Run: python3 -m unittest discover -s tests"""

import json
import os
import random
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generator import clues as C  # noqa: E402
from generator import fill as F  # noqa: E402
from generator.pattern import Slot  # noqa: E402


def slot(kind, line, start, word):
    cells = tuple((line, start + i) if kind == 'row' else (start + i, line) for i in range(len(word)))
    return Slot(kind, line, start, len(word), cells)


class FakeClaude:
    """Answers with clue_for(answer); records every call."""

    def __init__(self, clue_for):
        self.clue_for, self.calls = clue_for, []

    def __call__(self, system, user, schema):
        self.calls.append((system, user))
        items = re.findall(r'^(\d+)\. (\S+)$', user, re.M)
        clues = [{'id': int(i), 'clue': self.clue_for(a.translate(C.TO_REGULAR))} for i, a in items]
        clues = [c for c in clues if c['clue'] is not None]
        return {'clues': clues}, 0.01


class TestClueProblem(unittest.TestCase):
    def test_good(self):
        self.assertEqual(C.clue_problem('יקב', 'מקום ייצור יין'), '')
        self.assertEqual(C.clue_problem('את', 'כלי חפירה'), '')

    def test_answer_in_clue(self):
        self.assertTrue(C.clue_problem('שבת', 'יום שבת'))
        self.assertTrue(C.clue_problem('שבת', 'השבתון'))               # contains it (3+ letters)
        self.assertTrue(C.clue_problem('ימ', 'ליד הים'))                # final form in the clue, ה prefix
        self.assertTrue(C.clue_problem('גד', 'והגד'))                    # prefixes ו + ה
        self.assertEqual(C.clue_problem('גד', 'גדול'), '')              # 2 letters: only whole words

    def test_format(self):
        self.assertEqual(C.clue_problem('יקב', ''), 'empty')
        self.assertEqual(C.clue_problem('יקב', 'יין / ענבים'), 'contains /')
        self.assertEqual(C.clue_problem('יקב', 'א' * 61), 'too long')
        self.assertEqual(C.clue_problem('יקב', 'סוג ב. של יין'), 'looks like a line label')
        self.assertEqual(C.clue_problem('יקב', 'מספר 3. ביין'), 'looks like a line label')
        self.assertEqual(C.clue_problem('יקב', 'ר"ת של משהו'), '')


class TestWriteClues(unittest.TestCase):
    def setUp(self):
        self.filled = {
            slot('row', 0, 0, 'שבת'): 'שבת',
            slot('row', 0, 4, 'יקב'): 'יקב',
            slot('col', 0, 0, 'שמ'): 'שמ',
            slot('row', 1, 2, 'את'): 'את',
        }

    def test_all_good_in_one_call(self):
        fake = FakeClaude(lambda a: f'הגדרה ל{a[::-1]}')          # a different clue for each answer
        clues, cost = C.write_clues(self.filled, random.Random(1), run=fake)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(set(clues), set(self.filled))
        self.assertTrue(all(clues.values()))
        self.assertAlmostEqual(cost, 0.01)

    def test_answers_sent_with_final_letters(self):
        fake = FakeClaude(lambda a: 'הגדרה')
        C.write_clues(self.filled, random.Random(1), run=fake)
        user = fake.calls[0][1]
        self.assertIn('. שם', user)
        self.assertNotIn('. שמ\n', user + '\n')

    def test_leaks_and_missing_are_retried(self):
        answers = iter([None, 'שבת בבוקר'])   # first: missing; second: leaks the answer

        def clue_for(a):
            if a == 'שבת':
                return next(answers, 'יום המנוחה')
            return 'הגדרה טובה'
        fake = FakeClaude(clue_for)
        clues, _ = C.write_clues(self.filled, random.Random(1), run=fake)
        self.assertEqual(len(fake.calls), 3)
        self.assertIn('שבת', fake.calls[1][1])
        self.assertNotIn('יקב', fake.calls[1][1])                     # only the failed answer is asked again
        self.assertEqual(clues[slot('row', 0, 0, 'שבת')], 'יום המנוחה')

    def test_still_bad_after_retries_is_kept_and_logged(self):
        fake = FakeClaude(lambda a: 'יום שבת' if a == 'שבת' else f'הגדרה ל{a[::-1]}')
        logged = []
        clues, _ = C.write_clues(self.filled, random.Random(1), run=fake, log=logged.append)
        self.assertEqual(len(fake.calls), 1 + C.MAX_RETRIES)
        self.assertEqual(clues[slot('row', 0, 0, 'שבת')], 'יום שבת')
        self.assertEqual(len(logged), 1)

    def test_repeated_clue_is_retried(self):
        seen = {'שבת': iter(['יום המנוחה', 'יום שביעי'])}

        def clue_for(a):
            if a == 'יקב':
                return 'יום המנוחה.'                     # same as שבת's, apart from the period
            return next(seen[a]) if a in seen else f'הגדרה ל{a[::-1]}'
        fake = FakeClaude(clue_for)
        clues, _ = C.write_clues(self.filled, random.Random(1), run=fake)
        self.assertEqual(len(fake.calls), 1 + C.MAX_RETRIES)       # יקב keeps repeating it
        self.assertEqual(clues[slot('row', 0, 0, 'שבת')], 'יום המנוחה')   # the first one keeps it
        self.assertIn('יקב', fake.calls[1][1])
        self.assertNotIn('שבת', fake.calls[1][1])

    def test_clues_differing_in_numbers_are_not_repeats(self):
        numbers = iter(['1', '12', '123', '1234'])
        fake = FakeClaude(lambda a: f'הגדרה מספר {next(numbers)}')
        clues, _ = C.write_clues(self.filled, random.Random(1), run=fake)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(len(set(clues.values())), 4)

    def test_examples_exclude_this_puzzles_answers(self):
        fake = FakeClaude(lambda a: 'הגדרה')
        C.write_clues(self.filled, random.Random(1), run=fake)
        system = fake.calls[0][0]
        for answer in self.filled.values():
            self.assertNotIn(f'\n{C.with_final(answer)}: ', system)


class TestDefinitionsText(unittest.TestCase):
    def test_layout(self):
        clues = {
            slot('row', 0, 4, 'יקב'): 'מקום ייצור יין',
            slot('row', 0, 0, 'שבת'): 'יום המנוחה',
            slot('col', 11, 0, 'את'): 'כלי חפירה',
        }
        self.assertEqual(C.definitions_text(clues),
                         'אופקי:\nא. יום המנוחה / מקום ייצור יין\n\nאנכי:\n12. כלי חפירה\n')


@unittest.skipUnless(shutil.which('node') and os.path.exists(F.WORDS_PATH),
                     'needs node and data/words.txt')
class TestParserRoundTrip(unittest.TestCase):
    """The app's parser (definitions.js) reads back exactly the clues written."""

    def test_generated_puzzles(self):
        wl = F.WordList.load()
        for seed in range(5):
            pat, filled, _ = F.generate_filled(wl, random.Random(seed))
            # Clues with commas, parentheses and quotes, like real ones
            clues = {s: f'הגדרה, מספר {i} (עגה) ר"ת' for i, s in enumerate(C.ordered_slots(filled))}
            text = C.definitions_text(clues)
            parsed = json.loads(subprocess.run(
                ['node', '-e', 'const {parseDefinitions}=require("./definitions.js");'
                 'let t="";process.stdin.on("data",d=>t+=d).on("end",()=>'
                 'console.log(JSON.stringify(parseDefinitions(t))))'],
                input=text, capture_output=True, text=True, cwd=ROOT, check=True).stdout)
            for kind, key in (('row', 'rows'), ('col', 'cols')):
                for line in range(12):
                    expected = [clues[s] for s in C.ordered_slots(clues) if s.kind == kind and s.line == line]
                    entry = parsed[key][line]
                    self.assertFalse(entry['missing'], (kind, line))
                    self.assertEqual(entry['clues'], expected, (kind, line))


if __name__ == '__main__':
    unittest.main()
