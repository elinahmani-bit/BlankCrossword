"""Tests for generator/expand.py: which clues are worth expanding, the done
list, and the suggestions (Claude and Wikipedia replaced by stubs)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))
from generator import expand as E   # noqa: E402


def row(answer, clue):
    return {'answer': answer, 'clue': clue, 'source': 'puzzle', 'where': 'x'}


ROWS = [row('רומא', 'עיר באיטליה'), row('מילאנו', 'עיר באיטליה'), row('ניאון', 'יסוד כימי'),
        row('בר', 'פראי'), row('בר', 'תבואה'), row('שקט', 'דממה'), row('נבו', 'הר  בירדן')]


class TestExpandable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.done = os.path.join(self.tmp.name, 'done.tsv')

    def tearDown(self):
        self.tmp.cleanup()

    def test_both_signals_most_answers_first(self):
        found = E.expandable(ROWS, self.done)
        # 2+ answers, or a category word (spaces tidied); not one-answer ordinary clues
        self.assertEqual([e['clue'] for e in found], ['עיר באיטליה', 'הר בירדן', 'יסוד כימי'])
        self.assertEqual((found[0]['answers'], found[0]['done']), (['רומא', 'מילאנו'], ''))

    def test_done_goes_last_with_its_date(self):
        E.set_done('עיר באיטליה', path=self.done)
        E.set_done('הר בירדן', path=self.done)
        E.set_done('הר בירדן', False, path=self.done)
        found = E.expandable(ROWS, self.done)
        self.assertEqual([e['clue'] for e in found], ['הר בירדן', 'יסוד כימי', 'עיר באיטליה'])
        self.assertEqual([bool(e['done']) for e in found], [False, False, True])


class TestSuggest(unittest.TestCase):
    def setUp(self):
        self.real = E.articles
        E.articles = lambda titles: {t: (t if t != 'פאלרמו' else None) for t in titles}

    def tearDown(self):
        E.articles = self.real

    def test_suggestions(self):
        asked = []

        def run(system, user, schema):
            asked.append(user)
            return {'answers': ['רומא', 'נאפולי', 'פאלרמו', 'נאפולי', 'א', 'בר'], 'note': 'עוד יש'}, 0.012

        found, note, cost = E.suggest('עיר באיטליה', ROWS, run, seen=['טורינו'])
        self.assertIn('רומא, מילאנו', asked[0])          # existing answers in the request
        self.assertIn('טורינו', asked[0])                # and what was already suggested
        # existing, repeated and too short answers are dropped; Wikipedia marks the doubtful
        self.assertEqual([(s['answer'], s['article']) for s in found],
                         [('נאפולי', 'נאפולי'), ('פאלרמו', ''), ('בר', 'בר')])
        self.assertEqual(found[2]['clues'], ['פראי', 'תבואה'])   # already in the collection, other clues
        self.assertEqual((note, cost), ('עוד יש', 0.012))


class TestWithoutKind(unittest.TestCase):
    def test_without_kind(self):
        self.assertEqual(E.without_kind('הר קניה', 'הר באפריקה'), 'קניה')
        self.assertEqual(E.without_kind('הר השולחן', 'הר באפריקה'), 'הר השולחן')
        self.assertEqual(E.without_kind('קילימנג\'רו', 'הר באפריקה'), 'קילימנג\'רו')
        self.assertEqual(E.without_kind('הר קניה', 'מדינה באפריקה'), 'הר קניה')

    def test_checked_with_the_full_name(self):
        asked, real = [], E.articles
        E.articles = lambda titles: asked.extend(titles) or {t: t for t in titles}
        try:
            found, _, _ = E.suggest('הר באפריקה', ROWS, lambda *a: ({'answers': ['הר קניה']}, 0))
        finally:
            E.articles = real
        self.assertEqual((asked, found[0]['answer'], found[0]['article']), (['הר קניה'], 'קניה', 'הר קניה'))


if __name__ == '__main__':
    unittest.main()
