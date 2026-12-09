"""Tests for hint-server.py's endpoints, with a fake Claude (no real calls).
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
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location('hint_server', os.path.join(ROOT, 'hint-server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

ORIGIN = 'http://localhost:8000'   # one of the allowed origins


def fake_claude(system, user, schema):
    """Clues: a different made-up clue per answer. Hints: one candidate."""
    if 'clues' in schema['properties']:
        ids = re.findall(r'^(\d+)\. ', user, re.M)
        return {'clues': [{'id': int(i), 'clue': f'הגדרה מספר {i}'} for i in ids]}, 0.05
    return {'nudge': 'רמז', 'candidates': [{'answer': 'שלום', 'confidence': 'high'}]}, 0.01


@unittest.skipUnless(os.path.exists(server.gen_fill.WORDS_PATH), 'run tools/build-wordlist.py first')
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
        self.assertEqual(len(data['solution']), 12)
        self.assertTrue(all(len(row) == 12 and re.fullmatch(r'[א-ת.]+', row) for row in data['solution']))
        self.assertTrue(data['definitions'].startswith('אופקי:\nא. '))
        self.assertIn('\nאנכי:\n1. ', data['definitions'])
        # Every word of the solution has a clue: count them
        words = sum(len([w for w in line.split('.') if len(w) >= 2])
                    for line in data['solution'] + [''.join(r[c] for r in data['solution']) for c in range(12)])
        self.assertEqual(data['definitions'].count('הגדרה מספר'), words)
        self.assertAlmostEqual(data['cost_usd'], 0.05)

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

    def test_missing_word_list(self):
        saved_words, saved_path = server._words, server.gen_fill.WORDS_PATH
        server._words, server.gen_fill.WORDS_PATH = None, os.path.join(ROOT, 'data', 'no-such-file.txt')
        try:
            status, data = self.post('/generate', {})
            self.assertEqual(status, 503)
            self.assertIn('build-wordlist', data['error'])
        finally:
            server._words, server.gen_fill.WORDS_PATH = saved_words, saved_path

    def test_hint_still_works(self):
        status, data = self.post('/hint', {'clue': 'ברכה', 'pattern': '____', 'anchor': 'both'})
        self.assertEqual(status, 200, data)
        self.assertEqual([c['answer'] for c in data['candidates']], ['שלומ'])


if __name__ == '__main__':
    unittest.main()
