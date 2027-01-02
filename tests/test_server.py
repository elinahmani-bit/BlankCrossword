"""Tests for hint-server.py's endpoints. Puzzles come from the real collection
(data/collection.tsv); hints use a fake Claude (no real calls).
Run: python3 -m unittest discover -s tests"""

import importlib.util
import json
import os
import re
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))
spec = importlib.util.spec_from_file_location('hint_server', os.path.join(ROOT, 'helper', 'hint-server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

ORIGIN = 'http://localhost:8000'   # one of the allowed origins


def fake_claude(system, user, schema):
    """Hints: one candidate."""
    return {'nudge': 'רמז', 'candidates': [{'answer': 'שלום', 'confidence': 'high'}]}, 0.01


@unittest.skipUnless(os.path.exists(server.gen_collection.PATH), 'run tools/build-collection.py first')
class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_run = server.run_claude
        server.run_claude = fake_claude
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.url = f'http://127.0.0.1:{cls.httpd.server_address[1]}'
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        server.run_claude = cls.real_run

    def post(self, path, body, origin=ORIGIN):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method='POST',
                                     headers={'Content-Type': 'application/json', **({'Origin': origin} if origin else {})})
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b'{}')

    def test_generate(self):
        status, data = self.post('/generate', {'seed': 42})
        self.assertEqual(status, 200, data)
        self.assertEqual(data['seed'], 42)
        self.assertIsInstance(data['hints'], dict)                     # 💡 prepared, where written
        self.assertEqual(len(data['solution']), 12)
        self.assertTrue(all(len(row) == 12 and re.fullmatch(r'[א-ת.]+', row) for row in data['solution']))
        self.assertTrue(data['definitions'].startswith('אופקי:\nא. '))
        self.assertIn('\nאנכי:\n1. ', data['definitions'])
        # Every word is a collected answer, and gets one of its real clues, in reading order
        index = server.gen_clues.clue_index(server.gen_collection.read())
        lines = data['solution'] + [''.join(r[c] for r in data['solution']) for c in range(12)]
        answers = [w for line in lines for w in line.split('.') if len(w) >= 2]
        clues = [c for line in data['definitions'].splitlines() if re.match(r'^[א-ת\d]+\. ', line)
                 for c in line.split('. ', 1)[1].split(' / ')]
        self.assertEqual(len(clues), len(answers))
        for answer, clue in zip(answers, clues):
            self.assertIn(clue, index[answer], answer)
        self.assertNotIn('cost_usd', data)

    def test_same_seed_same_puzzle(self):
        a = self.post('/generate', {'seed': 7})[1]
        b = self.post('/generate', {'seed': 7})[1]
        self.assertEqual(a['solution'], b['solution'])

    def test_random_seed_when_none_given(self):
        status, data = self.post('/generate', b'')
        self.assertEqual(status, 200, data)
        self.assertIsInstance(data['seed'], int)

    def test_bad_requests(self):
        for body in ({'seed': 'x'}, {'seed': -1}, {'seed': True}, {'seed': 10 ** 9}, [1], b'{bad'):
            self.assertEqual(self.post('/generate', body)[0], 400, body)

    def test_origin_required(self):
        self.assertEqual(self.post('/generate', {}, origin=None)[0], 403)
        self.assertEqual(self.post('/generate', {}, origin='null')[0], 403)
        self.assertEqual(self.post('/generate', {}, origin='https://example.com')[0], 403)

    def test_one_at_a_time(self):
        server._generate_lock.acquire()
        try:
            self.assertEqual(self.post('/generate', {})[0], 429)
        finally:
            server._generate_lock.release()

    def test_missing_collection(self):
        saved_words, saved_path = server._words, server.gen_collection.PATH
        server._words, server.gen_collection.PATH = None, os.path.join(ROOT, 'data', 'no-such-file.tsv')
        try:
            status, data = self.post('/generate', {})
            self.assertEqual(status, 503)
            self.assertIn('build-collection', data['error'])
        finally:
            server._words, server.gen_collection.PATH = saved_words, saved_path

    def test_collection_reloaded_when_rebuilt(self):
        import tempfile
        rows = server.gen_collection.read()
        saved_path = server.gen_collection.PATH
        with tempfile.TemporaryDirectory() as tmp:
            server.gen_collection.PATH = os.path.join(tmp, 'collection.tsv')
            try:
                server.gen_collection.write(rows, server.gen_collection.PATH)
                word = server.gen_collection.grid_form(rows[-1]['answer'])
                self.assertIn(word, server.word_list())
                server.gen_collection.write([r for r in rows if server.gen_collection.grid_form(r['answer']) != word],
                                            server.gen_collection.PATH)
                os.utime(server.gen_collection.PATH, (1, 1))     # a different stamp, even within one second
                self.assertNotIn(word, server.word_list())
            finally:
                server.gen_collection.PATH = saved_path
                server._words = None

    def test_unwanted(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            saved = server.blocklists.UNWANTED
            server.blocklists.UNWANTED = os.path.join(tmp, 'unwanted-words')
            try:
                words = server.word_list()
                word = next(w for w in words.words[5] if w in words)   # a word in the list
                self.assertIn(word, words)
                status, data = self.post('/unwanted', {'word': word, 'seed': 12})
                self.assertEqual((status, data), (200, {'word': word, 'added': True}))
                self.assertNotIn(word, server.word_list())                 # gone right away
                self.assertEqual(self.post('/unwanted', {'word': word})[1]['added'], False)
                with open(server.blocklists.UNWANTED, encoding='utf-8') as f:
                    lines = f.read().splitlines()
                self.assertEqual(len(lines), 1)
                self.assertTrue(lines[0].startswith(word + '   # 👎 ') and lines[0].endswith('puzzle seed 12'))
                # A fresh load (e.g. after a restart) leaves it out too, without a rebuild
                server._words = None
                self.assertNotIn(word, server.word_list())
            finally:
                server.blocklists.UNWANTED = saved
                server._words = None

    def test_unwanted_bad_requests(self):
        for body in ({'word': 'abc'}, {'word': 'ש'}, {}, {'word': 'שלום', 'seed': 'x'}, [1], b'{bad'):
            self.assertEqual(self.post('/unwanted', body)[0], 400, body)
        self.assertEqual(self.post('/unwanted', {'word': 'שלום'}, origin=None)[0], 403)

    def test_waiting_wikipedia(self):
        import tempfile
        C, W = server.gen_collection, server.gen_wikipedia
        saved = (C.PATH, W.PREVIEW, W.SKIPPED, W.SOURCE)
        with tempfile.TemporaryDirectory() as tmp:
            C.PATH, W.PREVIEW, W.SKIPPED = (os.path.join(tmp, n) for n in ('c.tsv', 'p.tsv', 's.tsv'))
            W.SOURCE = os.path.join(tmp, 'none.csv')                       # no source: no stats
            try:
                C.write([], C.PATH)
                entry = {'answer': 'שלומ', 'title': 'שלום', 'definition': 'מצב של היעדר מלחמה'}
                W.add_preview([(entry, 'היפך מלחמה'), ({**entry, 'answer': 'ספר', 'title': 'ספר'}, 'כרך')], [], 'מושגים')
                status, data = self.post('/collection', {'action': 'waiting'})
                self.assertEqual((status, len(data['items']), data['stats']), (200, 2, []))
                status, data = self.post('/collection', {'action': 'adopt', 'answer': 'שלומ', 'clue': 'היפך מלחמה'})
                self.assertEqual((status, data['row']['answer'], data['row']['source']), (200, 'שלום', 'wikipedia'))
                self.assertEqual(self.post('/collection', {'action': 'adopt', 'answer': 'שלומ', 'clue': 'x'})[0], 409)
                self.assertEqual(self.post('/collection', {'action': 'reject_waiting', 'answer': 'ספר'})[0], 200)
                self.assertEqual([x['verdict'] for x in self.post('/collection', {'action': 'waiting'})[1]['items']], ['dismissed'])
                # 🧭: the Wikipedia item rejected, brought back, adopted; then ↩ needs the article in the source
                wiki = lambda: {c['word']: c for c in self.post('/collection', {'action': 'candidates'})[1]['candidates']
                                if c['source'] == 'wikipedia'}
                self.assertEqual((wiki()['ספר']['status'], wiki()['שלום']['status']), ('rejected', 'added'))
                self.assertEqual(self.post('/collection', {'action': 'restore_waiting', 'answer': 'ספר'})[0], 200)
                self.assertEqual(wiki()['ספר']['status'], 'open')
                self.assertEqual(self.post('/collection', {'action': 'adopt_more', 'title': 'שלום', 'answer': 'שלום',
                                                           'clue': 'ברכת פגישה'})[0], 200)
                self.assertEqual(len([p for p in wiki()['שלום']['pairs'] if p['own']]), 2)
                self.assertEqual(self.post('/collection', {'action': 'adopt_more', 'title': 'אין', 'answer': 'אין', 'clue': 'x'})[0], 409)
                self.assertEqual(self.post('/collection', {'action': 'return_wikipedia', 'answer': 'שלום', 'clue': 'ברכת פגישה'})[0], 409)
            finally:
                C.PATH, W.PREVIEW, W.SKIPPED, W.SOURCE = saved

    def test_run_add_wikipedia(self):
        import tempfile
        import time as _time
        W = server.gen_wikipedia
        saved = (server.WIKI_TOOL, W.SOURCE)
        with tempfile.TemporaryDirectory() as tmp:
            W.SOURCE = os.path.join(tmp, 'source.csv')
            with open(W.SOURCE, 'w', encoding='utf-8') as f:
                f.write('Word,Grid_Format,Length,Category,Definition\nשלום,שלומ,4,מושגים,מצב\n')
            # A fake tool: prints its arguments and a few lines; Ctrl+C (SIGINT) stops it with 130
            server.WIKI_TOOL = os.path.join(tmp, 'fake.py')
            with open(server.WIKI_TOOL, 'w', encoding='utf-8') as f:
                f.write('import sys, time\nprint("args:", " ".join(sys.argv[1:]))\n'
                        'try:\n    for i in range(int(sys.argv[sys.argv.index("--count") + 1])):\n'
                        '        print(f"batch {i + 1}"); time.sleep(0.2)\n'
                        '    print("result: suggested 3, rejected 1, cost $0.01")\n'
                        'except KeyboardInterrupt:\n    print("result: suggested 0, rejected 0, stopped"); sys.exit(130)\n')

            def wait_end():
                for _ in range(100):
                    p = self.post('/collection', {'action': 'progress', 'since': 0})[1]
                    if p['status'] != 'running':
                        return p
                    _time.sleep(0.1)

            try:
                ok = {'action': 'run', 'category': 'מושגים', 'count': 2, 'max_len': 9, 'words': 2}
                self.assertEqual(self.post('/collection', {**ok, 'count': 500})[0], 409)        # out of limits
                self.assertEqual(self.post('/collection', {**ok, 'min_len': 1})[0], 409)
                self.assertEqual(self.post('/collection', {**ok, 'min_len': 5, 'max_len': 4})[0], 409)
                self.assertEqual(self.post('/collection', {**ok, 'category': 'x; rm'})[0], 409)  # unknown category
                status, data = self.post('/collection', ok)
                self.assertEqual((status, data['status']), (200, 'running'))
                self.assertEqual(self.post('/collection', ok)[0], 409)                          # one at a time
                p = wait_end()
                self.assertEqual(p['status'], 'done')
                self.assertIn('--preview --category מושגים --count 2 --min-len 3 --max-len 9 --words 2', '\n'.join(p['lines']))
                self.assertEqual(p['summary'], 'result: suggested 3, rejected 1, cost $0.01')
                self.assertEqual(self.post('/collection', {'action': 'progress', 'since': p['total']})[1]['lines'], [])

                self.post('/collection', {**ok, 'count': 50})                                   # stop a long one
                _time.sleep(0.5)
                self.assertTrue(self.post('/collection', {'action': 'stop'})[1]['stopped'])
                p = wait_end()
                self.assertEqual((p['status'], p['summary']), ('stopped', 'result: suggested 0, rejected 0, stopped'))
                # The earlier run is kept, with its log; the current one has its elapsed time
                self.assertEqual([(h['tool'], h['status']) for h in p['history']], [('wikipedia', 'done')])
                self.assertGreater(p['seconds'], 0)
                log = self.post('/collection', {'action': 'run_log', 'index': 0})[1]['lines']
                self.assertEqual(log[-1], 'result: suggested 3, rejected 1, cost $0.01')
                self.assertEqual(self.post('/collection', {'action': 'run_log', 'index': 5})[0], 409)

                # 🛠 the tools page: write-hints and review-answers, through the same runner
                saved_tools = (server.HINTS_TOOL, server.REVIEW_TOOL, server.WIKIDATA_TOOL, server.BUILD_TOOL)
                server.HINTS_TOOL = server.REVIEW_TOOL = server.WIKIDATA_TOOL = server.BUILD_TOOL = server.WIKI_TOOL
                try:
                    hints = {'action': 'run', 'tool': 'hints', 'count': 2, 'model': 'sonnet', 'random': True, 'redo': False}
                    for bad in ({'model': 'gpt'}, {'count': 0}, {'count': '2'}, {'random': 'yes'}):
                        self.assertEqual(self.post('/collection', {**hints, **bad})[0], 409, bad)
                    self.assertEqual(self.post('/collection', {'action': 'run', 'tool': 'rm'})[0], 409)
                    self.assertEqual(self.post('/collection', hints)[1]['tool'], 'hints')
                    p = wait_end()
                    self.assertEqual(p['status'], 'done')
                    self.assertIn('args: --count 2 --model sonnet --random', '\n'.join(p['lines']))
                    self.post('/collection', {'action': 'run', 'tool': 'review', 'count': 1})   # its options are ignored
                    p = wait_end()
                    self.assertEqual((p['tool'], p['status']), ('review', 'error'))      # the fake needs --count: fails
                    status, tools = self.post('/collection', {'action': 'tools'})
                    self.assertEqual(status, 200)
                    self.assertEqual(tools['wikidata'][0]['category'], 'מדינות')
                    wd = {'action': 'run', 'tool': 'wikidata'}
                    for bad in (['x'], 'ערים', [1]):
                        self.assertEqual(self.post('/collection', {**wd, 'only': bad})[0], 409, bad)
                    self.post('/collection', {**wd, 'only': ['הרים', 'ערים', 'הרים']})
                    p = wait_end()
                    self.assertEqual(p['tool'], 'wikidata')
                    self.assertEqual(p['options'], {'only': ['ערים', 'הרים']})          # the script's order, once each
                    self.assertEqual(self.post('/collection', {'action': 'run', 'tool': 'newspaper', 'include_unfinished': 'yes'})[0], 409)
                    self.post('/collection', {'action': 'run', 'tool': 'newspaper', 'include_unfinished': True})
                    p = wait_end()
                    self.assertEqual(p['tool'], 'newspaper')
                    self.assertIn('args: --include-unfinished', '\n'.join(p['lines']))
                    self.assertIn('new', tools['newspaper'])
                finally:
                    server.HINTS_TOOL, server.REVIEW_TOOL, server.WIKIDATA_TOOL, server.BUILD_TOOL = saved_tools
            finally:
                server.WIKI_TOOL, W.SOURCE = saved

    def test_prepared_hints(self):
        import tempfile
        C, H = server.gen_collection, server.gen_hints
        saved = (C.PATH, H.PATH)
        with tempfile.TemporaryDirectory() as tmp:
            C.PATH, H.PATH = os.path.join(tmp, 'c.tsv'), os.path.join(tmp, 'h.tsv')
            try:
                C.write([{'answer': 'משי', 'clue': 'בד משובח', 'source': 'puzzle', 'where': 'x'}], C.PATH)
                status, _ = self.post('/collection', {'action': 'hint', 'answer': 'משי', 'clue': 'בד משובח',
                                                      'nudge': 'טקסטיל', 'hint': 'תולעת ה___'})
                self.assertEqual(status, 200)
                self.assertEqual(self.post('/collection', {'action': 'list'})[1]['hints'],
                                 {'משי\tבד משובח': ['טקסטיל', 'תולעת ה___']})
                self.assertEqual(self.post('/collection', {'action': 'hint', 'answer': 'גזר', 'clue': 'ירק',
                                                           'nudge': 'x', 'hint': 'y'})[0], 409)   # not a pair
                self.post('/collection', {'action': 'hint', 'answer': 'משי', 'clue': 'בד משובח', 'nudge': '', 'hint': ''})
                self.assertEqual(self.post('/collection', {'action': 'list'})[1]['hints'], {})
            finally:
                C.PATH, H.PATH = saved

    def test_expand(self):
        import tempfile
        C, X = server.gen_collection, server.gen_expand
        saved = (C.PATH, X.DONE, X.articles, server.run_claude)
        with tempfile.TemporaryDirectory() as tmp:
            C.PATH, X.DONE = os.path.join(tmp, 'c.tsv'), os.path.join(tmp, 'done.tsv')
            X.articles = lambda titles: {t: t for t in titles}
            server.run_claude = lambda *a: ({'answers': ['רומא', 'נאפולי']}, 0.01)
            try:
                C.write([{'answer': 'רומא', 'clue': 'עיר באיטליה', 'source': 'puzzle', 'where': 'x'},
                         {'answer': 'ונציה', 'clue': 'עיר באיטליה', 'source': 'puzzle', 'where': 'x'}], C.PATH)
                status, data = self.post('/collection', {'action': 'expandable'})
                self.assertEqual((status, [c['clue'] for c in data['clues']]), (200, ['עיר באיטליה']))
                status, data = self.post('/collection', {'action': 'expand', 'clue': 'עיר באיטליה', 'seen': []})
                self.assertEqual((status, [s['answer'] for s in data['suggestions']]), (200, ['נאפולי']))
                self.assertEqual(self.post('/collection', {'action': 'expand', 'clue': 'x', 'seen': 'bad'})[0], 409)
                self.assertEqual(self.post('/collection', {'action': 'expand_done', 'clue': 'עיר באיטליה'})[0], 200)
                self.assertTrue(self.post('/collection', {'action': 'expandable'})[1]['clues'][0]['done'])
                self.assertEqual(self.post('/collection', {'action': 'expand_done', 'clue': 'עיר באיטליה', 'on': False})[0], 200)
                self.assertEqual(self.post('/collection', {'action': 'expandable'})[1]['clues'][0]['done'], '')
            finally:
                C.PATH, X.DONE, X.articles, server.run_claude = saved

    def test_collection_editor(self):
        import tempfile
        from generator import wikipedia
        C, B = server.gen_collection, server.blocklists
        R = server.gen_review
        saved = (C.PATH, wikipedia.SKIPPED, B.UNWANTED, R.SUGGESTIONS, R.DISMISSED)
        with tempfile.TemporaryDirectory() as tmp:
            C.PATH, wikipedia.SKIPPED, B.UNWANTED, R.SUGGESTIONS, R.DISMISSED = (
                os.path.join(tmp, n) for n in ('c.tsv', 'skipped.tsv', 'unwanted-words', 's.tsv', 'd.tsv'))
            try:
                C.write([{'answer': 'חבל', 'clue': 'אזור', 'source': 'puzzle', 'where': 'x'}], C.PATH)
                status, data = self.post('/collection', {'action': 'list'})
                self.assertEqual(status, 200)
                self.assertEqual([r['answer'] for r in data['rows']], ['חבל'])
                self.assertEqual(data['unwanted'], [])

                status, data = self.post('/collection', {'action': 'add', 'answer': 'שלום', 'clue': 'היפך מלחמה'})
                self.assertEqual((status, data['rows'][0]['answer'], data['rows'][0]['source']), (200, 'שלום', 'manual'))
                status, data = self.post('/collection', {'action': 'add', 'answer': 'שלום, שקט', 'clue': 'היפך מלחמה'})
                self.assertEqual((status, [r['answer'] for r in data['rows']], data['existing']), (200, ['שקט'], ['שלום']))
                self.assertIn('שלומ', server.word_list())                       # used by 🎲 at once (grid form)
                self.assertEqual(self.post('/collection', {'action': 'add', 'answer': 'שלום', 'clue': 'היפך מלחמה'})[0], 409)

                status, data = self.post('/collection', {'action': 'edit', 'answer': 'חבל', 'clue': 'אזור',
                                                         'new_answer': 'חבל', 'new_clue': 'מחוז'})
                self.assertEqual((status, data['row']['clue'], data['row']['source']), (200, 'מחוז', 'puzzle'))

                # Spelling: respell all pairs of an answer; a suggestion is listed until applied or dismissed
                C.add('קבונקי', 'מועט אבל משובח', C.PATH)
                with open(server.gen_review.SUGGESTIONS, 'w', encoding='utf-8') as f:
                    f.write('קבונקי\tקב ונקי\ttitle\n')
                self.assertEqual(self.post('/collection', {'action': 'list'})[1]['suggestions'],
                                 {'קבונקי': {'suggestion': 'קב ונקי', 'reason': server.gen_review.REASONS['title']}})
                status, data = self.post('/collection', {'action': 'respell', 'answer': 'קבונקי', 'new_answer': 'קב ונקי'})
                self.assertEqual((status, data), (200, {'changed': 1}))
                self.assertEqual(self.post('/collection', {'action': 'list'})[1]['suggestions'], {})
                self.assertIn('קבונקי', server.word_list())                     # the grid form is unchanged
                self.assertEqual(self.post('/collection', {'action': 'respell', 'answer': 'קב ונקי',
                                                           'new_answer': 'קב נקי'})[0], 409)   # other letters
                self.assertEqual(self.post('/collection', {'action': 'dismiss', 'answer': 'חבל', 'suggestion': 'ח בל'})[0], 200)
                self.assertEqual(server.gen_review.read_dismissed(), {('חבל', 'ח בל')})

                status, data = self.post('/collection', {'action': 'delete', 'answer': 'שלום', 'clue': 'היפך מלחמה'})
                self.assertEqual((status, data), (200, {'left': 0}))
                self.assertNotIn('שלומ', server.word_list())

                self.assertEqual(self.post('/collection', {'action': 'unwanted', 'answer': 'חבל', 'on': True})[0], 200)
                self.assertNotIn('חבל', server.word_list())
                self.assertEqual(self.post('/collection', {'action': 'list'})[1]['unwanted'], ['חבל'])
                self.assertEqual(self.post('/collection', {'action': 'unwanted', 'answer': 'חבל', 'on': False})[0], 200)
                self.assertIn('חבל', server.word_list())

                for body in ({'action': 'nope'}, {}, {'action': 'add', 'answer': 'שלום'}, [1], b'{bad',
                             {'action': 'edit', 'answer': 1, 'clue': 'x', 'new_answer': 'x', 'new_clue': 'x'},
                             {'action': 'unwanted', 'answer': 'חבל', 'on': 'yes'}):
                    self.assertIn(self.post('/collection', body)[0], (400, 409), body)
                self.assertEqual(self.post('/collection', {'action': 'delete', 'answer': 'אבג', 'clue': 'x'})[0], 409)
                self.assertEqual(self.post('/collection', {'action': 'list'}, origin=None)[0], 403)
                self.assertEqual(self.post('/collection', {'action': 'list'}, origin='null')[0], 403)
            finally:
                C.PATH, wikipedia.SKIPPED, B.UNWANTED, R.SUGGESTIONS, R.DISMISSED = saved
                server._words = None

    def test_wikidata_candidates(self):
        import tempfile
        from generator import wikidata as WD
        C, B = server.gen_collection, server.blocklists
        W = server.gen_wikipedia
        saved = (C.PATH, B.UNWANTED, WD.CANDIDATES, WD.REJECTED, W.PREVIEW)
        with tempfile.TemporaryDirectory() as tmp:
            C.PATH, B.UNWANTED, WD.CANDIDATES, WD.REJECTED, W.PREVIEW = (
                os.path.join(tmp, n) for n in ('c.tsv', 'unwanted-words', 'cand.tsv', 'rej.tsv', 'preview.tsv'))
            try:
                C.write([{'answer': 'רומא', 'clue': 'בירת איטליה', 'source': 'puzzle', 'where': 'x'},
                         {'answer': 'ביחאווה', 'clue': 'מילה אחרת', 'source': 'puzzle', 'where': 'x'}], C.PATH)
                WD.write_candidates([
                    {'word': 'רומא', 'category': 'ערים', 'description': 'בירת איטליה', 'sitelinks': 300, 'freq': 900},
                    {'word': 'טירנה', 'category': 'ערים', 'description': 'בירת אלבניה', 'sitelinks': 200, 'freq': 0},
                    {'word': 'ביחאווה', 'category': 'ערים', 'description': 'עיר בפולין', 'sitelinks': 9, 'freq': 0},
                ])
                cands = lambda: self.post('/collection', {'action': 'candidates'})[1]['candidates']
                words = lambda: [(c['word'], c['status']) for c in cands() if c['status'] != 'added']
                added = lambda: {c['word']: [(p['answer'], p['clue'], p['source']) for p in c['pairs'] if p['own']] for c in cands() if c['status'] == 'added'}
                self.assertEqual(words(), [('טירנה', 'open'), ('ביחאווה', 'open')])    # by fame
                # The collection has רומא with the same clue: added; ביחאווה with another one: open, with it shown
                self.assertEqual(added(), {'רומא': []})
                self.assertEqual([(p['clue'], p['own']) for c in cands() if c['word'] == 'ביחאווה' for p in c['pairs']], [('מילה אחרת', False)])

                status, data = self.post('/collection', {'action': 'accept', 'answer': 'טירנה', 'clue': 'בירה בבלקן', 'category': 'ערים'})
                self.assertEqual((status, data['row']['source'], data['row']['where']), (200, 'wikidata', 'ויקינתונים: ערים'))
                self.assertIn('טירנה', server.word_list())
                self.assertEqual(self.post('/collection', {'action': 'reject', 'answer': 'ביחאווה', 'category': 'ערים'})[0], 200)
                self.assertEqual(words(), [('ביחאווה', 'rejected')])
                self.assertEqual(added()['טירנה'], [('טירנה', 'בירה בבלקן', 'wikidata')])
                self.assertEqual(self.post('/collection', {'action': 'unreject', 'answer': 'ביחאווה'})[0], 200)
                self.assertEqual(words(), [('ביחאווה', 'open')])
                # A wikidata pair deleted in the editor is not offered again
                self.post('/collection', {'action': 'delete', 'answer': 'טירנה', 'clue': 'בירה בבלקן'})
                self.assertIn(('טירנה', 'rejected'), words())
                self.assertEqual(self.post('/collection', {'action': 'reject', 'answer': 'abc'})[0], 409)

                # Picked under a shorter answer: the Wikidata name is kept in 'where', and hides the item
                WD.unreject('טירנה')
                status, data = self.post('/collection', {'action': 'accept', 'word': 'טירנה', 'answer': 'טירנ',
                                                         'clue': 'בירה בבלקן', 'category': 'ערים'})
                self.assertEqual((status, data['row']['answer'], data['row']['where']), (200, 'טירן', 'ויקינתונים: ערים · טירנה'))
                self.assertNotIn('טירנה', [w for w, _ in words()])
                self.assertEqual(added()['טירנה'], [('טירן', 'בירה בבלקן', 'wikidata')])
                # ↩ back to the candidates: out of the collection, offered again (not rejected)
                self.assertEqual(self.post('/collection', {'action': 'return', 'answer': 'טירן', 'clue': 'בירה בבלקן'})[0], 200)
                self.assertIn(('טירנה', 'open'), words())
                self.assertEqual(self.post('/collection', {'action': 'return', 'answer': 'רומא', 'clue': 'בירת איטליה'})[0], 409)
                # Renamed later in 📚: still hidden
                self.post('/collection', {'action': 'accept', 'answer': 'טירנה', 'clue': 'בירה בבלקן', 'category': 'ערים'})
                self.post('/collection', {'action': 'edit', 'answer': 'טירנה', 'clue': 'בירה בבלקן',
                                          'new_answer': 'טירן', 'new_clue': 'בירה בבלקן'})
                self.assertNotIn('טירנה', [w for w, _ in words()])
                self.assertEqual(added()['טירנה'], [('טירן', 'בירה בבלקן', 'wikidata')])
            finally:
                C.PATH, B.UNWANTED, WD.CANDIDATES, WD.REJECTED, W.PREVIEW = saved
                server._words = None

    def test_answer_lengths(self):
        import tempfile
        from unittest import mock
        C, Ln = server.gen_collection, server.gen_lengths
        saved = (C.PATH, Ln.CACHE)
        with tempfile.TemporaryDirectory() as tmp:
            C.PATH, Ln.CACHE = os.path.join(tmp, 'c.tsv'), os.path.join(tmp, 'length-demand.json')
            try:
                C.write([{'answer': a, 'clue': 'רמז', 'source': 'manual', 'where': 'x'} for a in ('אי', 'ספר', 'שלום')], C.PATH)
                with mock.patch.object(Ln, 'PATTERNS', 2):
                    status, body = self.post('/collection', {'action': 'lengths'})
                self.assertEqual(status, 200)
                self.assertEqual(body['answers'], 3)
                self.assertEqual(body['patterns'], 2)
                self.assertEqual({r['label']: r['answers'] for r in body['rows']}.get('2'), 1)
            finally:
                C.PATH, Ln.CACHE = saved

    def test_pages_served(self):
        for name in ('puzzle/', 'puzzle/app.js', 'manage/collection.html', 'manage/collection.js', 'manage/candidates.html',
                     'manage/candidates.js', 'tools/tools.html', 'tools/tools.js', 'manage/'):
            with urllib.request.urlopen(f'{self.url}/{name}', timeout=10) as res:
                self.assertEqual(res.status, 200, name)
        with urllib.request.urlopen(f'{self.url}/', timeout=10) as res:          # → the puzzle
            self.assertTrue(res.url.endswith('/puzzle/'))
            self.assertIn(b'app.js', res.read())
        for name in ('tools/add-wikipedia.py', 'helper/hint-server.py', 'collection.html', '../data/collection.tsv'):
            with self.assertRaises(urllib.error.HTTPError, msg=name):
                urllib.request.urlopen(f'{self.url}/{name}', timeout=10)

    def test_hint_still_works(self):
        status, data = self.post('/hint', {'clue': 'ברכה', 'pattern': '____', 'anchor': 'both'})
        self.assertEqual(status, 200, data)
        self.assertEqual([c['answer'] for c in data['candidates']], ['שלומ'])


if __name__ == '__main__':
    unittest.main()
