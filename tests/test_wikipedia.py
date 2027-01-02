"""Tests for generator/wikipedia.py (fake Claude). Run: python3 -m unittest discover -s tests"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
from generator import wikipedia as W  # noqa: E402

CAT = W.CATEGORY


def row(word, definition, grid=None, category=CAT):
    return {'Word': word, 'Grid_Format': grid or word, 'Category': category, 'Definition': definition}


class TestSelect(unittest.TestCase):
    ROWS = [
        row('שלום', 'מצב של היעדר מלחמה', grid='שלומ'),
        row('ספר', 'טקסט מודפס שדפיו כרוכים'),
        row('ספר', 'כפילות'),                                   # the same answer again
        row('מראה', 'מראָה היא התקן המחזיר אור'),                # niqqud
        row('כהן', 'קטגוריה:שמות משפחה'),                        # stub
        row('לוי', 'שם משפחה עברי'),                             # a surname
        row('איתן גל', 'חייל', grid='איתנגל'),                   # two words
        row('גן', 'שטח מעובד'),                                  # too short
        row('נדיר', 'מילה שאינה ברשימת השכיחות'),                # not in the frequency list
        row('יין', 'משקה', category='אישים'),                    # another category
        row('חבל', 'אזור'),                                      # excluded below
    ]
    FREQ = {'שלום': 900, 'ספר': 500, 'מראה': 300, 'כהן': 999, 'לוי': 999, 'גן': 999, 'יין': 999, 'חבל': 999}

    def test_category_spelling(self):
        rows = [{'Category': 'טבע, מדע ורפואה'}, {'Category': 'אישים'}]
        for name in ('טבע, מדע ורפואה', 'טבע מדע ורפואה', 'טבע_מדע_ורפואה'):
            self.assertEqual(W.resolve_category(rows, name)[0], 'טבע, מדע ורפואה')
        self.assertEqual(W.resolve_category(rows, 'טבע'), (None, ['אישים', 'טבע, מדע ורפואה']))

    def test_select(self):
        picked = W.select(self.ROWS, 10, self.FREQ, exclude={'חבל'}, rank='freq')
        self.assertEqual([(e['answer'], e['title'], e['definition']) for e in picked], [
            ('שלומ', 'שלום', 'מצב של היעדר מלחמה'),
            ('ספר', 'ספר', 'טקסט מודפס שדפיו כרוכים'),
            ('מראה', 'מראה', 'מראה היא התקן המחזיר אור'),
        ])

    def test_count_takes_the_most_common(self):
        self.assertEqual([e['answer'] for e in W.select(self.ROWS, 2, self.FREQ, {'חבל'}, rank='freq')], ['שלומ', 'ספר'])

    def test_by_fame(self):
        # Every single word counts (נדיר too, though it isn't in the frequency list), best known first;
        # an Israeli place gets a bonus; entries not looked up yet come last
        rows = self.ROWS + [row('מלאה', 'מושב בחבל תענך בישראל'), row('קורוב', 'כפר בפולין')]
        fame = {'שלום': 100, 'ספר': 3, 'מראה': 50, 'נדיר': 60, 'מלאה': 7, 'קורוב': 20}
        picked = [e['answer'] for e in W.select(rows, 10, {}, {'חבל'}, rank='fame', fame=fame)]
        self.assertEqual(picked, ['שלומ', 'נדיר', 'מראה', 'מלאה', 'קורוב', 'ספר'])
        self.assertEqual(W.select(rows, 10, {}, {'חבל'}, fame={})[0]['answer'], 'מלאה')   # none looked up: by answer

    def test_words_and_max_len(self):
        rows = [row('ים המלח', 'אגם מלוח', grid='ימהמלח'), row('תל אביב יפו', 'עיר', grid='תלאביביפו'),
                row('ירושלים', 'בירת ישראל', grid='ירושלימ'), row('אנציקלופדיה', 'מאגר ידע', grid='אנציקלופדיה')]
        found = lambda **kw: sorted(e['title'] for e in W.candidates(rows, set(), CAT, **kw).values())  # noqa: E731
        self.assertEqual(found(), ['ירושלים'])                                   # the defaults: 1 word, up to 7
        self.assertEqual(found(words=2), ['ים המלח', 'ירושלים'])                 # 3 words still out
        self.assertEqual(found(words=3, max_len=11), ['אנציקלופדיה', 'ים המלח', 'ירושלים', 'תל אביב יפו'])

    def test_fetch_fame_caches(self):
        calls, real = [], (W.all_sitelinks, W.sitelinks)
        W.all_sitelinks = lambda log=None: calls.append('qlever') or {'שלום': 120, 'ספר': 80, 'קאסל': 107}
        try:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, 'fame.tsv')
                quiet = lambda *a: None  # noqa: E731
                # One query fills the cache; a title it doesn't know gets 0
                self.assertEqual(W.fetch_fame(['שלום', 'לא ידוע'], path, quiet)['לא ידוע'], 0)
                self.assertEqual(W.read_fame(path), {'שלום': 120, 'ספר': 80, 'קאסל': 107, 'לא ידוע': 0})
                W.fetch_fame(['ספר', 'לא ידוע'], path, quiet)                     # all cached: no query
                self.assertEqual(calls, ['qlever'])
                self.assertEqual(W.fetch_fame(['חדש לגמרי'], path, quiet)['חדש לגמרי'], 0)   # complete: 0, no query
                self.assertEqual(calls, ['qlever'])
                W.fetch_fame(['ספר'], path, quiet, refresh=True)
                self.assertEqual(calls, ['qlever', 'qlever'])
                # QLever down: the missing titles are looked up 50 at a time
                def down(log=None):
                    raise OSError('down')
                W.all_sitelinks = down
                W.sitelinks = lambda titles: {t: 5 for t in titles}
                with open(path, encoding='utf-8') as f:
                    lines = f.readlines()
                with open(path, 'w', encoding='utf-8') as f:
                    f.writelines(lines[1:])                                       # an old cache, not complete
                self.assertEqual(W.fetch_fame(['חדש'], path, quiet)['חדש'], 5)
                self.assertEqual(W.read_fame(path)['חדש'], 5)
        finally:
            W.all_sitelinks, W.sitelinks = real


class TestShorten(unittest.TestCase):
    def test_accept_reject_and_checks(self):
        entries = [{'answer': a, 'title': a, 'definition': 'הגדרה'} for a in ('שקט', 'דולר', 'חצי', 'בגלל', 'משחק', 'רוב')]
        replies = [
            {'id': 0, 'keep': True, 'clue': 'דממה', 'reason': ''},
            {'id': 1, 'keep': True, 'clue': 'מטבע אמריקאי', 'reason': ''},
            {'id': 2, 'keep': True, 'clue': 'מחצית', 'reason': ''},                # contains the answer
            {'id': 3, 'keep': False, 'clue': '', 'reason': 'title of a magazine'},
            {'id': 4, 'keep': True, 'clue': 'שעשוע / בידור', 'reason': ''},        # slash
            # no reply for id 5
        ]
        calls = []

        def run(system, user, schema):
            calls.append(user)
            return {'items': replies}, 0.1

        accepted, rejected, cost = W.shorten(entries, run, examples=[{'answer': 'יקב', 'clue': 'מקום ייצור יין'}],
                                             log=lambda m: None)
        self.assertEqual([(e['answer'], c) for e, c in accepted], [('שקט', 'דממה'), ('דולר', 'מטבע אמריקאי')])
        self.assertEqual([e['answer'] for e, _ in rejected], ['חצי', 'בגלל', 'משחק'])
        self.assertIn('title of a magazine', rejected[1][1])
        self.assertAlmostEqual(cost, 0.1)
        self.assertIn('יקב — מקום ייצור יין', calls[0])
        self.assertIn('5. רוב — הגדרה', calls[0])

    def test_batches(self):
        entries = [{'answer': f'א{"ב" * i}', 'title': 'x', 'definition': 'y'} for i in range(2, 7)]
        sizes = []

        def run(system, user, schema):
            sizes.append(user.count(' — y'))
            return {'items': []}, 0

        W.shorten(entries, run, batch=2, log=lambda m: None)
        self.assertEqual(sizes, [2, 2, 1])


class TestPrompt(unittest.TestCase):
    def test_prompt_file_and_category(self):
        sent = []
        run = lambda system, user, schema: sent.append((system, user)) or ({'items': []}, 0)  # noqa: E731
        W.shorten([{'answer': 'אדירימ', 'title': 'אדירים', 'definition': 'מושב בחבל תענך'}], run,
                  log=lambda *a: None, category='מקומות וגאוגרפיה')
        system, user = sent[0]
        self.assertNotIn('<!--', system)                       # the file's notes aren't sent
        self.assertIn('Any other category', system)
        self.assertTrue(user.startswith('Category: מקומות וגאוגרפיה'))
        self.assertIn('0. אדירים — מושב בחבל תענך', user)


class TestReviewItems(unittest.TestCase):
    """The Wikipedia side of 🧭: open, rejected (by Claude or by you, with undo), added (↩ back)."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.preview, self.skipped, self.coll = (os.path.join(d, n) for n in ('preview.tsv', 'skipped.tsv', 'coll.tsv'))
        self.source, self.fame = os.path.join(d, 'source.csv'), os.path.join(d, 'fame.tsv')
        with open(self.source, 'w', encoding='utf-8') as f:
            f.write('Word,Grid_Format,Length,Category,Definition\nהכנרת,הכנרת,5,מקומות,ימה בצפון ישראל\n'
                    'טוקיו,טוקיו,5,מקומות,בירת יפן\nקורוב,קורוב,5,מקומות,כפר בפולין\n')
        with open(self.fame, 'w', encoding='utf-8') as f:
            f.write('#complete\t2027-01-01\nהכנרת\t60\nטוקיו\t250\nקורוב\t3\n')
        W.add_preview([({'answer': 'הכנרת', 'title': 'הכנרת', 'definition': 'ימה בצפון ישראל'}, 'ימה בצפון'),
                       ({'answer': 'טוקיו', 'title': 'טוקיו', 'definition': 'בירת יפן'}, 'בירת יפן')],
                      [({'answer': 'קורוב', 'title': 'קורוב', 'definition': 'כפר בפולין'}, 'לא מוכר')], 'מקומות', self.preview)
        W.SOURCE, self.saved_source = self.source, W.SOURCE
        self.C = W.collection

    def tearDown(self):
        W.SOURCE = self.saved_source
        self.tmp.cleanup()

    def items(self):
        rows = self.C.read(self.coll)
        return {x['word']: x for x in W.review_items(rows, self.preview, self.source, self.fame)}

    def test_the_flow(self):
        x = self.items()
        self.assertEqual({w: v['status'] for w, v in x.items()}, {'הכנרת': 'open', 'טוקיו': 'open', 'קורוב': 'rejected'})
        self.assertEqual(list(x)[0], 'טוקיו')                                  # best known first
        self.assertEqual((x['קורוב']['reason'], x['הכנרת']['description']), ('Claude: לא מוכר', 'ימה בצפון'))
        self.assertGreater(x['הכנרת']['fame'], 7)                             # Israel bonus
        # Adopted with an edited answer: an "added" item for the article, with its pair
        W.adopt('הכנרת', 'ימה בצפון', self.preview, self.coll, written='כנרת')
        x = self.items()
        self.assertEqual(x['הכנרת']['status'], 'added')
        self.assertEqual([(p['answer'], p['own']) for p in x['הכנרת']['pairs']], [('כנרת', True)])
        # ↩ back to waiting, with its clue
        W.return_to_waiting('כנרת', 'ימה בצפון', self.preview, self.coll)
        self.assertEqual((self.items()['הכנרת']['status'], self.C.read(self.coll)), ('open', []))
        # Rejected by you, then brought back: the skipped list forgets it
        W.reject_waiting('טוקיו', self.preview, self.skipped)
        self.assertEqual(self.items()['טוקיו']['status'], 'rejected')
        self.assertIn('טוקיו', W.read_skipped(self.skipped))
        self.assertIn('טוקיו', W.excluded([], self.skipped, self.preview))
        W.restore_waiting('טוקיו', self.preview, self.skipped)
        self.assertEqual(self.items()['טוקיו']['status'], 'open')
        self.assertNotIn('טוקיו', W.read_skipped(self.skipped))
        # Claude's rejection brought back: waits with no clue yet
        W.restore_waiting('קורוב', self.preview, self.skipped)
        self.assertEqual((self.items()['קורוב']['status'], self.items()['קורוב']['description']), ('open', ''))
        with self.assertRaises(self.C.EditError):
            W.restore_waiting('קורוב', self.preview, self.skipped)


class TestLengthRange(unittest.TestCase):
    def test_min_and_max_len(self):
        rows = [{'Word': w, 'Grid_Format': w, 'Category': 'מושגים', 'Definition': 'הגדרה טובה'} for w in ('קן', 'טל', 'ספר', 'מחברת', 'אי')]
        pick = lambda **kw: sorted(W.candidates(rows, set(), 'מושגים', **kw))   # noqa: E731
        self.assertEqual(pick(), ['מחברת', 'ספר'])                              # the default: 3 to 7
        self.assertEqual(pick(min_len=2, max_len=3), ['אי', 'טל', 'ספר', 'קנ'])
        self.assertEqual(pick(min_len=1, max_len=2), ['אי', 'טל', 'קנ'])         # never below 2
        self.assertEqual(pick(min_len=4, max_len=5), ['מחברת'])

    def test_a_two_letter_answer_leaks_only_as_a_word(self):
        self.assertTrue(W.leaks('קנ', 'קן של ציפור'))
        self.assertFalse(W.leaks('קנ', 'קנה סוף'))
        self.assertEqual(W.clue_problem('טל', 'לחות הבוקר'), None)


class TestOnBatch(unittest.TestCase):
    def test_each_batch_handed_over(self):
        entries = [{'answer': a, 'title': a, 'definition': 'הגדרה'} for a in ('אבג', 'דהו', 'זחט')]
        run = lambda system, user, schema: ({'items': [{'id': 0, 'keep': True, 'clue': 'רמז', 'reason': ''},  # noqa: E731
                                                       {'id': 1, 'keep': False, 'clue': '', 'reason': 'לא'}]}, 0)
        batches = []
        W.shorten(entries, run, batch=2, log=lambda *a: None, on_batch=lambda a, r: batches.append((len(a), len(r))))
        self.assertEqual(batches, [(1, 1), (1, 0)])    # the 2nd batch has one entry (its id 1 reply is ignored)


class TestSkipped(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'skipped.tsv')
            self.assertEqual(W.read_skipped(path), set())
            W.append_skipped([('הארצ', 'שם של עיתון', 'הארץ')], path)
            W.append_skipped([('ואנ', 'no\tmeaning\n', 'ואן')], path)
            self.assertEqual(W.read_skipped(path), {'הארצ', 'ואנ'})
            self.assertLessEqual({'יקב', 'הארצ', 'ואנ'}, W.excluded([{'answer': 'יקב'}], path))



class TestPreview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        j = lambda n: os.path.join(self.tmp.name, n)  # noqa: E731
        self.preview, self.skipped, self.coll = j('preview.tsv'), j('skipped.tsv'), j('c.tsv')
        from generator import collection as C
        self.C = C
        C.write([{'answer': 'יקב', 'clue': 'מקום ייצור יין', 'source': 'puzzle', 'where': 'x'}], self.coll)
        entry = lambda a, t: {'answer': a, 'title': t, 'definition': f'הגדרה של {t}'}  # noqa: E731
        W.add_preview([(entry('שלומ', 'שלום'), 'היפך מלחמה'), (entry('ספר', 'ספר'), 'כרך')],
                      [(entry('הארצ', 'הארץ'), 'שם של עיתון')], 'מושגים', self.preview)

    def tearDown(self):
        self.tmp.cleanup()

    def test_waiting_items_are_not_picked_again(self):
        items = W.read_preview(self.preview)
        self.assertEqual({a: i['verdict'] for a, i in items.items()}, {'שלומ': 'keep', 'ספר': 'keep', 'הארצ': 'reject'})
        self.assertLessEqual({'שלומ', 'הארצ'}, W.excluded([], self.skipped, self.preview))

    def test_adopt_and_reject(self):
        row = W.adopt('שלומ', 'ההפך ממלחמה', self.preview, self.coll)     # with an edited clue
        self.assertEqual((row['answer'], row['clue'], row['source'], row['where']), ('שלום', 'ההפך ממלחמה', 'wikipedia', 'שלום'))
        self.assertIn('שלום', [r['answer'] for r in self.C.read(self.coll)])
        with self.assertRaises(self.C.EditError):
            W.adopt('ספר', 'ספר טוב', self.preview, self.coll)                 # the clue has the answer
        with self.assertRaises(self.C.EditError):
            W.adopt('שלומ', 'שוב', self.preview, self.coll)                     # no longer waiting
        W.reject_waiting('ספר', self.preview, self.skipped)
        self.assertEqual({k: v['verdict'] for k, v in W.read_preview(self.preview).items()}, {'הארצ': 'reject', 'ספר': 'dismissed'})
        self.assertIn('ספר', W.read_skipped(self.skipped))
        with self.assertRaises(self.C.EditError):
            W.adopt('ספר', 'כרך', self.preview, self.coll)                      # rejected: not waiting
        with self.assertRaises(self.C.EditError):
            W.reject_waiting('ספר', self.preview, self.skipped)

    def test_adopt_with_an_edited_answer(self):
        row = W.adopt('שלומ', 'היפך מלחמה', self.preview, self.coll, written='  שלום ')
        self.assertEqual((row['answer'], row['where']), ('שלום', 'שלום'))
        # e.g. without a leading ה; the article's title stays in `where`
        W.add_preview([({'answer': 'הכנרת', 'title': 'הכנרת', 'definition': 'ימה בצפון'}, 'ימה בצפון')], [], 'מקומות', self.preview)
        row = W.adopt('הכנרת', 'ימה בצפון', self.preview, self.coll, written='כנרת')
        self.assertEqual((row['answer'], row['where']), ('כנרת', 'הכנרת'))
        with self.assertRaises(self.C.EditError):
            W.adopt('ספר', 'כרך עבה', self.preview, self.coll, written='כרך')   # the edited answer is in the clue
        self.assertIn('ספר', W.read_preview(self.preview))                      # so it still waits

    def test_stats(self):
        source = [row('שלום', 'מצב', grid='שלומ'), row('ספר', 'כרך'), row('יקב', 'מקום'), row('חבל', 'אזור'),
                  row('גן', 'קצר מדי'), row('יין', 'משקה', category='אישים')]
        freq = {}                                               # not needed: every single word counts
        W.append_skipped([('חבל', 'x', 'חבל')], self.skipped)
        W.reject_waiting('ספר', self.preview, self.skipped)
        stats = {c['category']: c for c in W.stats(source, self.C.read(self.coll), freq, self.skipped, self.preview)}
        self.assertEqual(stats[CAT], {'category': CAT, 'entries': 5, 'eligible': 4, 'collected': 1,
                                      'rejected': 2, 'waiting': 1, 'left': 0})
        self.assertEqual(stats['אישים']['left'], 1)

if __name__ == '__main__':
    unittest.main()
