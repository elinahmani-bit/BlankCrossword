"""Tests for generator/hints.py: the answer check, writing in batches with a
stub Claude, resuming, editing, and a generated puzzle's hints."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))
from generator import hints as H   # noqa: E402
from generator.pattern import Slot  # noqa: E402


def row(answer, clue):
    return {'answer': answer, 'clue': clue, 'source': 'puzzle', 'where': 'x'}


class TestLeaks(unittest.TestCase):
    def test_leaks(self):
        self.assertTrue(H.leaks('משי', 'תולעת המשי ניזונה מעלי תות'))          # inside a word
        self.assertTrue(H.leaks('קב ונקי', 'מעט אבל ונקי'))                    # one of its words
        self.assertTrue(H.leaks('פו', 'הדוב פו אוהב דבש'))                      # a short answer, as a word
        self.assertFalse(H.leaks('פו', 'חברם של חזרזיר ואיה, מכור לדבש'))
        self.assertTrue(H.leaks('ננסי', 'העיר ננסי'))                          # final letters don't matter
        self.assertFalse(H.leaks('משי', 'תולעת ה___ ניזונה מעלי תות'))

    def test_problem(self):
        self.assertEqual(H.problem('משי', 'בד', ''), 'missing')
        self.assertEqual(H.problem('משי', 'בד ' * 30, 'x'), 'too long')
        self.assertIsNone(H.problem('משי', 'מונח מעולם הטקסטיל', 'תולעת ה___'))


class TestWrite(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'hints.tsv')
        self.prompt = os.path.join(self.tmp.name, 'p.md')
        with open(self.prompt, 'w', encoding='utf-8') as f:
            f.write('<!-- a note\nfor me -->\nWrite hints.\n')
        self.real_prompt, H.PROMPT = H.PROMPT, self.prompt

    def test_move_keeps_the_hints_of_an_edited_pair(self):
        H.save('אוקינוס', 'מקווה מים עצום', 'כחול וגדול', 'האוקיינוס השקט', path=self.path)
        self.assertTrue(H.move('אוקינוס', 'מקווה מים עצום', 'אוקיינוס', 'מקווה מים עצום', self.path))
        index = H.read(self.path)
        self.assertNotIn(H.key('אוקינוס', 'מקווה מים עצום'), index)
        moved = index[H.key('אוקיינוס', 'מקווה מים עצום')]
        self.assertEqual((moved['answer'], moved['nudge']), ('אוקיינוס', 'כחול וגדול'))
        # A clue edit too; hints the new pair already has win; no hints: nothing to move
        H.save('אוקיינוס', 'ים ענק', 'משלו', 'משלו', path=self.path)
        self.assertFalse(H.move('אוקיינוס', 'מקווה מים עצום', 'אוקיינוס', 'ים ענק', self.path))
        self.assertEqual(H.read(self.path)[H.key('אוקיינוס', 'ים ענק')]['nudge'], 'משלו')
        self.assertFalse(H.move('ים', 'אין רמזים', 'ימה', 'אין רמזים', self.path))

    def tearDown(self):
        H.PROMPT = self.real_prompt
        self.tmp.cleanup()

    def test_prompt_without_comments(self):
        self.assertEqual(H.system_prompt(), 'Write hints.')

    def test_write_resume_and_edit(self):
        rows = [row('משי', 'בד משובח'), row('גזר', 'ירק שורש'), row('משי', 'בד  משובח'), row('ננסי', 'עיר בצרפת')]
        todo = H.pending(rows, H.read(self.path))
        self.assertEqual(len(todo), 3)                                          # the same pair once
        sent = []

        def run(system, user, schema):
            sent.append((system, user))
            return {'items': [{'id': 0, 'nudge': 'טקסטיל', 'hint': 'תולעת ה___'},
                              {'id': 1, 'nudge': 'ירק', 'hint': 'כתום, אהוב על ארנבים'}]}, 0.02

        written, failed, cost = H.write_hints(todo, run, batch=2, path=self.path, log=lambda *a: None)
        self.assertEqual(sent[0][0], 'Write hints.')
        self.assertIn('0. משי — בד משובח', sent[0][1])
        self.assertEqual([r['answer'] for r, _, _ in written], ['משי', 'גזר', 'ננסי'])
        self.assertEqual(failed, [])
        self.assertAlmostEqual(cost, 0.04)
        self.assertEqual(H.pending(rows, H.read(self.path)), [])                 # nothing left

        # A hint with the answer is dropped, and the pair stays pending
        H.save('ננסי', 'עיר בצרפת', '', '', path=self.path)
        leak = lambda *a: ({'items': [{'id': 0, 'nudge': 'עיר', 'hint': 'ננסי שבלורן'}]}, 0.01)  # noqa: E731
        written, failed, _ = H.write_hints([row('ננסי', 'עיר בצרפת')], leak, path=self.path, log=lambda *a: None)
        self.assertEqual((written, failed[0][1].split(':')[0]), ([], 'contains the answer'))
        self.assertEqual([r['answer'] for r in H.pending(rows, H.read(self.path))], ['ננסי'])

        H.save('משי', 'בד משובח', 'בד', 'מתולעים', path=self.path)
        self.assertEqual(H.read(self.path)[('משי', 'בד משובח')]['hint'], 'מתולעים')

    def test_puzzle_hints(self):
        index = {('משי', 'בד משובח'): {'nudge': 'טקסטיל', 'hint': 'תולעת ה___'}}
        a = Slot('row', 0, 0, 3, ((0, 0), (0, 1), (0, 2)))
        b = Slot('row', 0, 4, 3, ((0, 4), (0, 5), (0, 6)))
        filled = {a: 'משי', b: 'גזר'}
        clues = {a: 'בד משובח', b: 'ירק שורש'}
        self.assertEqual(H.puzzle_hints(filled, clues, index), {'row|0|0': ['טקסטיל', 'תולעת ה___']})


if __name__ == '__main__':
    unittest.main()
