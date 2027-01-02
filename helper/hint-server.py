#!/usr/bin/env python3
"""Local hint helper for the Blank Crossword app.

The web app (served from GitHub Pages or localhost) can't run programs, so it
sends hint requests here. This helper runs `claude -p` (Claude Code in
non-interactive mode, using this machine's Claude Code login) with no tools,
and returns ranked candidate answers plus a nudge.

    python3 hint-server.py            # then open http://127.0.0.1:8765

It also generates new puzzles (POST /generate) from the collection of solved
puzzles (data/collection.tsv, built by tools/build-collection.py): a black-cell
pattern, a fill with collected answers, and each answer's real clue. No AI is
involved. See docs/GENERATOR-GUIDE.md.

It also serves the app itself at that address, so the page and the helper
share one origin (a page opened by double-clicking index.html has a "null"
origin, which the helper refuses: sandboxed frames on any website have it too).

Security: listens on 127.0.0.1 only; accepts requests only from the app's
origins; accepts only a clue + letter pattern (validated), a generate
request (at most a seed), or one Hebrew word to add to tools/unwanted-words
(👎), never a free-form prompt; Claude runs with no tools
and no saved session.
"""
import collections
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from generator import blocklists
from generator import claude_cli
from generator import clues as gen_clues
from generator import collection as gen_collection
from generator import expand as gen_expand
from generator import hints as gen_hints
from generator import lengths as gen_lengths
from generator import fill as gen_fill
from generator import review as gen_review
from generator import wikidata as gen_wikidata
from generator import wikipedia as gen_wikipedia

HOST = '127.0.0.1'
PORT = int(os.environ.get('HINT_PORT', '8765'))
ALLOWED_ORIGINS = {
    'https://elinahmani-bit.github.io',
    f'http://127.0.0.1:{PORT}',
    f'http://localhost:{PORT}',
    'http://localhost:8000',
    'http://127.0.0.1:8000',
}
ALLOWED_ORIGINS |= set(filter(None, os.environ.get('HINT_ORIGINS', '').split(',')))
MODEL = os.environ.get('HINT_MODEL', 'opus')
TIMEOUT_S = 120
MAX_BODY = 4096

# Static files of the app, by their path in the repository (nothing else is served):
# the puzzle, data management (📚 🧭) and the tools page. / goes to the puzzle.
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the repository (this is helper/)
STATIC_FILES = {
    'puzzle/index.html': 'text/html; charset=utf-8',
    'puzzle/app.js': 'text/javascript; charset=utf-8',
    'puzzle/definitions.js': 'text/javascript; charset=utf-8',
    'puzzle/style.css': 'text/css; charset=utf-8',
    'manage/collection.html': 'text/html; charset=utf-8',
    'manage/collection.js': 'text/javascript; charset=utf-8',
    'manage/candidates.html': 'text/html; charset=utf-8',
    'manage/candidates.js': 'text/javascript; charset=utf-8',
    'tools/tools.html': 'text/html; charset=utf-8',
    'tools/tools.js': 'text/javascript; charset=utf-8',
}
FOLDER_INDEX = {'puzzle/': 'puzzle/index.html', 'manage/': 'manage/collection.html', 'tools/': 'tools/tools.html'}

FINALS = str.maketrans('םןץףך', 'מנצפכ')
PATTERN_RE = re.compile(r'^[א-ת_]{2,12}$')

SYSTEM_PROMPT = """You help solve Hebrew blank crosswords (תשבץ ריק), one word at a time.

Answer conventions of these puzzles:
- No final letter forms: write מ נ צ פ כ instead of ם ן ץ ף ך.
- Multi-word answers are written joined, without spaces or punctuation.
- A person may be given by last name alone, or by full name in either order
  (last name + first name, or first name + last name), joined.
- Defective spelling (כתיב חסר, without extra ו/י) is common; consider both
  full and defective spellings.
- Classic Hebrew crossword vocabulary is common: short, rare, biblical or
  archaic words and synonyms that appear mostly in crosswords.
- Places include small Israeli localities (moshavim, kibbutzim).

You get a clue and, when known, a letter pattern of the cells the word occupies, where "_"
is an unknown letter. If the length is marked exact, every candidate must have
exactly that length and match every given letter. Otherwise the word may be
shorter than the pattern, with only the listed lengths possible (the leftover
cells are black or stand-alone letters): "starts at the first cell" fixes its
first letter, "ends at the last cell" fixes its last letter, "anywhere" fixes
neither; given letters inside the word must still match. If the pattern is unknown, the length is unknown too: give the
most likely answers of any length (2-12 letters).

Return up to 8 candidate answers ranked best first, each with a confidence,
and a short nudge in Hebrew: a hint that helps without revealing the answer or
its letters (e.g. the category, the spelling convention, "שם פרטי ושם משפחה").
Only output answers you believe could really fit the clue."""

SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['nudge', 'candidates'],
    'properties': {
        'nudge': {'type': 'string'},
        'candidates': {
            'type': 'array',
            'items': {
                'type': 'object',
                'additionalProperties': False,
                'required': ['answer', 'confidence'],
                'properties': {
                    'answer': {'type': 'string'},
                    'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']},
                },
            },
        },
    },
}

_cache = {}
_cache_lock = threading.Lock()


def normalize(word):
    word = word.translate(FINALS)
    return ''.join(ch for ch in word if 'א' <= ch <= 'ת')


ANCHORS = ('both', 'start', 'end', 'none')


def say_lengths(lengths):
    """[2, 3, 4, 6] -> '2-4 or 6' (consecutive lengths shown as a range)."""
    groups = []
    for n in lengths:
        if groups and n == groups[-1][1] + 1:
            groups[-1][1] = n
        else:
            groups.append([n, n])
    words = [f'{a}' if a == z else f'{a}-{z}' for a, z in groups]
    return words[0] if len(words) == 1 else ', '.join(words[:-1]) + ' or ' + words[-1]


def user_prompt(clue, pattern, anchor, lengths):
    """The per-request message sent to Claude (the system prompt is fixed)."""
    if not pattern:
        return f'Clue: "{clue}"\nPattern: unknown (length and letters unknown)'
    if anchor == 'both':
        return f'Clue: "{clue}"\nPattern: {pattern} (length {len(pattern)}, exact)'
    where = {
        'start': 'starts at the first cell, may end early',
        'end': 'ends at the last cell, may start late',
        'none': 'anywhere within these cells',
    }[anchor]
    return f'Clue: "{clue}"\nPattern: {pattern} ({say_lengths(lengths)} letters: {where})'


def run_claude(system, user, schema):
    """The Claude call (looked up at call time, so tests can replace it)."""
    return claude_cli.run_claude(system, user, schema, model=MODEL, timeout=TIMEOUT_S)


def ask_claude(clue, pattern, anchor, lengths):
    data, cost = run_claude(SYSTEM_PROMPT, user_prompt(clue, pattern, anchor, lengths), SCHEMA)
    candidates = []
    seen = set()
    for c in data.get('candidates', []):
        ans = normalize(str(c.get('answer', '')))
        if len(ans) >= 2 and ans not in seen:
            seen.add(ans)
            candidates.append({'answer': ans, 'confidence': c.get('confidence', 'low')})
    return {'nudge': str(data.get('nudge', ''))[:400], 'candidates': candidates[:8],
            'cost_usd': cost}


# ----- 📥 Running add-wikipedia from 📚 (the waiting view's form) -----
# One run at a time, as a separate process: the same command as in a terminal
# (tools/add-wikipedia.py --preview ...), its output kept for the page and
# echoed here. ⏹ sends it Ctrl+C (SIGINT); it saves after each batch.
WIKI_TOOL = os.path.join(APP_DIR, 'tools', 'add-wikipedia.py')
HINTS_TOOL = os.path.join(APP_DIR, 'tools', 'write-hints.py')
REVIEW_TOOL = os.path.join(APP_DIR, 'tools', 'review-answers.py')
BUILD_TOOL = os.path.join(APP_DIR, 'tools', 'build-collection.py')
WIKIDATA_TOOL = os.path.join(APP_DIR, 'tools', 'wikidata-download.py')      # what ▶ runs (tests swap it)
WIKIDATA_SCRIPT = os.path.join(APP_DIR, 'tools', 'wikidata-download.py')    # where its categories are listed


def wikidata_categories():
    """The download's categories, in its order (its CATEGORIES list, read from the script)."""
    import ast
    with open(WIKIDATA_SCRIPT, encoding='utf-8') as f:
        tree = ast.parse(f.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'CATEGORIES' for t in node.targets):
            return [ast.literal_eval(item.elts[0]) for item in node.value.elts]
    return []
RUN_LIMITS = {'count': (1, 200), 'min_len': (2, 12), 'max_len': (2, 12), 'words': (1, 3)}
HINT_MODELS = ('sonnet', 'opus', 'haiku')


class ToolRun:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.lines = []
        self.status = 'idle'        # running | done | stopped | error
        self.tool = ''              # wikipedia | hints | review
        self.stop_asked = False
        self.started = ''           # 'YYYY-MM-DD HH:MM', to mark the run's items as new
        self.started_at = 0.0       # time.time() at the start, and at the end (for the elapsed time)
        self.ended_at = 0.0
        self.options = {}
        self.history = []           # the earlier runs, newest first (🛠's output pane), at most HISTORY

    def start(self, category, count, max_len, words, min_len=3):
        """add-wikipedia --preview (🛠 Tools)"""
        self.start_tool('wikipedia', [WIKI_TOOL, '--preview', '--category', category, '--count', str(count),
                                      '--min-len', str(min_len), '--max-len', str(max_len), '--words', str(words)],
                        f'▶ {category} · {count} · {min_len}–{max_len} אותיות · עד {words} מילים',
                        {'category': category, 'count': count, 'min_len': min_len, 'max_len': max_len, 'words': words})

    def start_tool(self, tool, args, title, options):
        """Any of the tools: args after the Python interpreter (the script first)."""
        with self.lock:
            if self.status == 'running':
                raise gen_collection.EditError('הרצה קודמת עדיין פועלת')
            cmd = [sys.executable, '-u', *args]
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         text=True, encoding='utf-8', errors='replace', cwd=APP_DIR,
                                         env={**os.environ, 'PYTHONUNBUFFERED': '1'},
                                         # A helper started in the background ignores Ctrl+C, and so would the
                                         # tool; with the default restored, ⏹ (SIGINT) stops it as Ctrl+C does
                                         preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
            if self.status != 'idle':
                self._archive()
            self.lines = [title]
            self.status = 'running'
            self.started_at, self.ended_at = time.time(), 0.0
            self.tool = tool
            self.stop_asked = False
            self.started = time.strftime('%Y-%m-%d %H:%M')
            self.options = options
            print(f'run: {" ".join(cmd[2:])}', file=sys.stderr)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            line = line.rstrip('\n')
            print(f'  [{os.path.basename(proc.args[2])}] {line}', file=sys.stderr)
            with self.lock:
                self.lines.append(line)
        proc.stdout.close()
        code = proc.wait()
        with self.lock:
            if self.status == 'running':
                stopped = code in (130, -signal.SIGINT) or (self.stop_asked and code != 0)
                self.status = 'done' if code == 0 else 'stopped' if stopped else 'error'
                self.ended_at = time.time()

    def stop(self):
        with self.lock:
            if self.status != 'running' or not self.proc:
                return False
            self.stop_asked = True
            self.proc.send_signal(signal.SIGINT)
            return True

    HISTORY = 8

    def _summary(self):
        return next((l for l in reversed(self.lines) if l.startswith('result: ')), '')

    def _archive(self):
        """The finished run into the history (its log too, up to 2,000 lines)."""
        self.history.insert(0, {'tool': self.tool, 'status': self.status, 'started': self.started, 'started_at': self.started_at,
                                'seconds': round((self.ended_at or time.time()) - self.started_at, 1),
                                'summary': self._summary(), 'options': self.options, 'lines': self.lines[-2000:]})
        del self.history[self.HISTORY:]

    def progress(self, since=0):
        with self.lock:
            end = self.ended_at or time.time()
            return {'status': self.status, 'tool': self.tool, 'lines': self.lines[since:], 'total': len(self.lines),
                    'started': self.started, 'started_at': self.started_at, 'options': self.options, 'summary': self._summary(),
                    'seconds': round(end - self.started_at, 1) if self.started_at else 0,
                    'history': [{k: v for k, v in h.items() if k != 'lines'} for h in self.history]}

    def last_started(self, tool):
        """When the tool's last run started ('YYYY-MM-DD HH:MM'; '' if none): its items are "חדש"."""
        with self.lock:
            if self.tool == tool and self.status != 'idle':
                return self.started
            return next((h['started'] for h in self.history if h['tool'] == tool), '')

    def past_log(self, index):
        with self.lock:
            if not 0 <= index < len(self.history):
                raise gen_collection.EditError('ההרצה כבר לא שמורה')
            return self.history[index]['lines']


_tool_run = ToolRun()


def run_options(req):
    """The run form's options, checked: numbers within RUN_LIMITS, and a
    category that exists in the source (by its exact name)."""
    out = {}
    req = {'min_len': gen_wikipedia.MIN_LEN, **req}     # an older page sends no min_len
    for key, (low, high) in RUN_LIMITS.items():
        value = req.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise gen_collection.EditError(f'ערך לא תקין: {key}')
        out[key] = value
    category = req.get('category')
    names = sorted({r.get('Category', '') for r in gen_wikipedia.cached_source()} - {''})
    if category not in names:
        raise gen_collection.EditError('קטגוריה לא מוכרת')
    out['category'] = category
    return out


# ----- Puzzle generation -----
_words = None          # WordList of the collection's answers
_clue_index = None     # {answer: [clue, ...]}
_sources = {}         # {(answer, clue): where it came from} (see clues.source_index)
_written = {}         # {(answer, clue): the answer as written} (for the 📏 hint's shape)
_collection_stamp = None
_words_lock = threading.Lock()
_generate_lock = threading.Lock()   # one generation at a time
_lengths_lock = threading.Lock()
MAX_SEED = 10 ** 9


def word_list():
    """The collection's answers as a WordList, without the words in the lists
    (blocked / unwanted). Reloaded when data/collection.tsv changes, so a
    rebuilt collection is used without restarting the helper."""
    global _words, _clue_index, _collection_stamp
    with _words_lock:
        path = gen_collection.PATH
        if not os.path.exists(path):
            raise FileNotFoundError('collection missing: run python3 tools/build-collection.py')
        stamp = (os.path.getmtime(path), os.path.getsize(path))
        if _words is None or stamp != _collection_stamp:
            rows = gen_collection.read(path)
            words = gen_fill.WordList.from_answers(gen_collection.grid_form(r['answer']) for r in rows)
            for word in blocklists.read_all():
                words.remove(word)
            _words, _clue_index, _collection_stamp = words, gen_clues.clue_index(rows), stamp
            _sources.clear()
            _sources.update(gen_clues.source_index(rows))
            _written.clear()
            _written.update(gen_clues.written_index(rows))
            print(f'collection: {len(words.position)} answers loaded', file=sys.stderr)
        return _words


def generate_puzzle(seed):
    """A new puzzle: {definitions, solution, seed, seconds}."""
    start = time.monotonic()
    rng = random.Random(seed)
    words = word_list()
    pattern, filled, tries = gen_fill.generate_filled(words, rng)
    clues = gen_clues.pick_clues(filled, _clue_index, rng)
    return {
        'definitions': gen_clues.definitions_text(clues),
        'sources': gen_clues.clue_sources(filled, clues, _sources),
        'shapes': gen_clues.clue_shapes(filled, clues, _written),
        'hints': gen_hints.puzzle_hints(filled, clues, gen_hints.read()),   # 💡 prepared (tools/write-hints.py)
        'solution': gen_fill.solution_rows(pattern, filled),
        'seed': seed,
        'seconds': round(time.monotonic() - start, 1),
        'patterns': tries,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = 'CrosswordHint/1'

    def _origin(self):
        origin = self.headers.get('Origin', '')
        return origin if origin in ALLOWED_ORIGINS else None

    def _send(self, status, body, origin):
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        if origin:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):  # CORS preflight (incl. Chrome's private/local network access)
        origin = self._origin()
        if not origin:
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', origin)
        self.send_header('Access-Control-Allow-Methods', 'GET, POST')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Access-Control-Max-Age', '600')
        self.send_header('Vary', 'Origin')
        self.end_headers()

    def do_GET(self):
        origin = self._origin()
        path = self.path.split('?', 1)[0]
        if path == '/health':
            self._send(200, {'ok': True}, origin)
            return
        name = path.lstrip('/')
        if name in ('', 'index.html') or name.rstrip('/') in ('puzzle', 'manage', 'tools') and not name.endswith('/'):
            # The root (as on GitHub Pages) → the puzzle; a folder without its slash → with it
            self.send_response(302)
            self.send_header('Location', '/puzzle/' if name in ('', 'index.html') else f'/{name}/')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        name = FOLDER_INDEX.get(name, name)
        if name in STATIC_FILES:
            with open(os.path.join(APP_DIR, name), 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', STATIC_FILES[name])
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            self.wfile.write(data)
            return
        self._send(404, {'error': 'not found'}, origin)

    def do_POST(self):
        origin = self._origin()
        if not origin:
            self._send(403, {'error': 'origin not allowed'}, None)
            return
        if self.path == '/generate':
            self._generate(origin)
            return
        if self.path == '/unwanted':
            self._unwanted(origin)
            return
        if self.path == '/collection':
            self._collection(origin)
            return
        if self.path != '/hint':
            self._send(404, {'error': 'not found'}, origin)
            return
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > MAX_BODY:
            self._send(400, {'error': 'bad request size'}, origin)
            return
        try:
            req = json.loads(self.rfile.read(length))
            clue = str(req['clue']).strip()
            pattern = str(req['pattern']).translate(FINALS)
            anchor = req.get('anchor') or ('both' if req.get('exact') else 'start')
            n = len(pattern)
            lengths = req.get('lengths') or ([n] if anchor == 'both' else list(range(2, n + 1)))
            lengths = sorted({int(x) for x in lengths})
        except (ValueError, KeyError, TypeError):
            self._send(400, {'error': 'bad request'}, origin)
            return
        if (not (1 <= len(clue) <= 200) or (pattern and not PATTERN_RE.match(pattern))
                or anchor not in ANCHORS
                or (pattern and not all(2 <= x <= len(pattern) for x in lengths))):
            self._send(400, {'error': 'bad clue or pattern'}, origin)
            return

        key = (clue, pattern, anchor, tuple(lengths))
        # Show what is asked (research log); the system prompt is SYSTEM_PROMPT above
        prompt = user_prompt(clue, pattern, anchor, lengths).replace('\n', '\n    ')
        if 'anchor' not in req:
            prompt += '\n    (request from an older app version - reload the page / push the update)'
        prompt += f'\n    (from {origin})'
        with _cache_lock:
            cached = _cache.get(key)
        if cached:
            print(f'--- prompt (cached, no new call):\n    {prompt}', file=sys.stderr)
            self._send(200, {**cached, 'cached': True}, origin)
            return
        print(f'--- prompt:\n    {prompt}', file=sys.stderr)
        try:
            result = ask_claude(clue, pattern, anchor, lengths)
        except subprocess.TimeoutExpired:
            self._send(504, {'error': 'claude timed out'}, origin)
            return
        except Exception as e:  # report, don't crash the server
            print(f'hint error: {e}', file=sys.stderr)
            self._send(502, {'error': str(e)[:300]}, origin)
            return
        with _cache_lock:
            _cache[key] = result
        print(f'hint: "{clue}" {pattern} → {[c["answer"] for c in result["candidates"]]}'
              f' (${result.get("cost_usd") or 0:.3f})', file=sys.stderr)
        self._send(200, result, origin)

    def _generate(self, origin):
        length = int(self.headers.get('Content-Length') or 0)
        if length < 0 or length > MAX_BODY:
            self._send(400, {'error': 'bad request size'}, origin)
            return
        try:
            req = json.loads(self.rfile.read(length) or b'{}')
            seed = req.get('seed')
            if seed is None:
                seed = random.randrange(MAX_SEED)
            if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < MAX_SEED:
                raise ValueError
        except (ValueError, AttributeError):
            self._send(400, {'error': 'bad request'}, origin)
            return
        if not _generate_lock.acquire(blocking=False):
            self._send(429, {'error': 'already generating a puzzle'}, origin)
            return
        try:
            print(f'--- generate: seed {seed} (from {origin})', file=sys.stderr)
            result = generate_puzzle(seed)
        except FileNotFoundError as e:
            print(f'generate error: {e}', file=sys.stderr)
            self._send(503, {'error': str(e)}, origin)
            return
        except Exception as e:  # report, don't crash the server
            print(f'generate error: {e}', file=sys.stderr)
            self._send(502, {'error': str(e)[:300]}, origin)
            return
        finally:
            _generate_lock.release()
        print(f'generate: seed {seed} done in {result["seconds"]} s'
              f' ({result["patterns"]} patterns tried)', file=sys.stderr)
        self._send(200, result, origin)

    def _unwanted(self, origin):
        """👎: add a word to tools/unwanted-words, and drop it from the loaded word list."""
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > MAX_BODY:
            self._send(400, {'error': 'bad request size'}, origin)
            return
        try:
            req = json.loads(self.rfile.read(length))
            word = blocklists.normalize(req['word'])
            seed = req.get('seed')
            if not word or (seed is not None and (isinstance(seed, bool) or not isinstance(seed, int))):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            self._send(400, {'error': 'bad request'}, origin)
            return
        note = f'👎 {time.strftime("%Y-%m-%d")}' + (f', puzzle seed {seed}' if seed is not None else '')
        try:
            added = blocklists.append(word, note)
        except OSError as e:
            self._send(500, {'error': f'could not write the list: {e}'}, origin)
            return
        with _words_lock:
            if _words is not None:
                _words.remove(word)
        print(f'unwanted: {word} ' + ('added to tools/unwanted-words' if added else '(already listed)'),
              file=sys.stderr)
        self._send(200, {'word': word, 'added': added}, origin)

    def _collection(self, origin):
        """The collection editor (collection.html): list (with spelling
        suggestions), add, edit, delete, respell or dismiss a suggestion, and
        mark an answer unwanted (or not). Every change is written to the files
        at once; the generator reloads the collection on the next 🎲."""
        global _words
        length = int(self.headers.get('Content-Length') or 0)
        if length <= 0 or length > MAX_BODY:
            self._send(400, {'error': 'bad request size'}, origin)
            return
        try:
            req = json.loads(self.rfile.read(length))
            action = req['action']
            if not isinstance(req, dict) or not isinstance(action, str):
                raise ValueError
            text = {k: req[k] for k in ('answer', 'clue', 'new_answer', 'new_clue', 'suggestion', 'category', 'word', 'title', 'nudge', 'hint')
                    if k in req}
            if not all(isinstance(v, str) and len(v) <= 300 for v in text.values()):
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError):
            self._send(400, {'error': 'bad request'}, origin)
            return
        C = gen_collection
        try:
            if action == 'list':
                rows = C.read(C.PATH)
                hints = {f'{answer}\t{clue}': [r['nudge'], r['hint']] for (answer, clue), r in gen_hints.read().items()}
                self._send(200, {'rows': rows, 'hints': hints, 'suggestions': gen_review.current(rows), 'unwanted': sorted(blocklists.read(blocklists.UNWANTED)[0]),
                                 'blocked': sorted(blocklists.read(blocklists.BLOCKED)[0])}, origin)
                return
            if action == 'add':
                # Several answers to one clue, separated by commas
                added, existing = C.add_many(text['answer'], text['clue'])
                result = {'rows': added, 'existing': existing}
            elif action == 'edit':
                row, respelled = C.edit(text['answer'], text['clue'], text['new_answer'], text['new_clue'])
                gen_hints.move(text['answer'], text['clue'], row['answer'], row['clue'])   # 💡 stay with the pair
                result = {'row': row, 'respelled': respelled}
            elif action == 'respell':      # apply a spelling suggestion to all the answer's pairs
                result = {'changed': C.respell(text['answer'], text['new_answer'])}
            elif action == 'dismiss':      # a spelling suggestion that is wrong
                gen_review.dismiss(text['answer'], text['suggestion'])
                result = {}
            elif action == 'delete':
                result = {'left': C.delete(text['answer'], text['clue'])}
            elif action == 'return_wikipedia':   # ↩ a Wikipedia pair back to the waiting items (🧭)
                result = {'key': gen_wikipedia.return_to_waiting(text['answer'], text['clue'])}
            elif action == 'restore_waiting':    # ↩ a rejected Wikipedia item waits again (🧭)
                gen_wikipedia.restore_waiting(C.grid_form(text['answer']))
                result = {}
            elif action == 'adopt_more':         # ✔ another clue for an added Wikipedia article (🧭)
                title = text.get('title', '')
                if not any(r['source'] == 'wikipedia' and r['where'] == title for r in C.read(C.PATH)):
                    raise C.EditError('הערך לא נמצא באוסף')
                problem = gen_wikipedia.clue_problem(C.grid_form(text['answer']), gen_wikipedia.clean(text['clue']))
                if problem:
                    raise C.EditError({'no clue': 'חסרה הגדרה', 'clue contains the answer': 'ההגדרה מכילה את התשובה'}.get(problem, 'הגדרה לא תקינה'))
                added, existing = C.add_many(text['answer'], gen_wikipedia.clean(text['clue']), source='wikipedia', where=title)
                if not added:
                    raise C.EditError('הצמד הזה כבר קיים באוסף')
                result = {'row': added[0]}
            elif action == 'return':       # ↩ a Wikidata pair back to the candidates
                row = next((r for r in C.read(C.PATH) if r['answer'] == text['answer'] and r['clue'] == text['clue']), None)
                if not row or row['source'] != 'wikidata':
                    raise C.EditError('רק צמד מוויקינתונים אפשר להחזיר למועמדים')
                result = {'left': C.delete(text['answer'], text['clue'], forget=False)}
            # The Wikidata candidates page (candidates.html)
            elif action == 'candidates':   # 🧭: Wikidata items and Wikipedia ones (waiting for review)
                rows = C.read(C.PATH)
                items = [{**c, 'source': 'wikidata', 'id': f"wikidata\t{c['word']}\t{c['category']}", 'definition': '',
                          'reason': ''} for c in gen_wikidata.candidates(rows)]
                items += gen_wikipedia.review_items(rows)
                self._send(200, {'candidates': items, 'new_since': _tool_run.last_started('wikipedia')}, origin)
                return
            elif action == 'accept':
                # word: the Wikidata name; answer: as it goes into the collection (may be shorter)
                result = {'row': gen_wikidata.accept(text.get('word') or text['answer'], text['clue'],
                                                     text.get('category', ''), text['answer'])}
            elif action == 'reject':
                if not C.grid_form(text['answer']):
                    raise C.EditError('בקשה לא תקינה')
                gen_wikidata.reject(text['answer'], text.get('category', ''))
                result = {}
            elif action == 'unreject':
                gen_wikidata.unreject(text['answer'])
                result = {}
            elif action == 'hint':         # 💡 a pair's prepared hints, edited (both empty: cleared)
                if not any(C.grid_form(r['answer']) == C.grid_form(text['answer']) and r['clue'] == text['clue']
                           for r in C.read(C.PATH)):
                    raise C.EditError('הצמד לא נמצא באוסף')
                gen_hints.save(text['answer'], text['clue'], req.get('nudge', ''), req.get('hint', ''))
                result = {}
            # 📥 Wikipedia items waiting for review (add-wikipedia.py --preview)
            elif action == 'waiting':
                rows = C.read(C.PATH)
                stats = []
                if os.path.exists(gen_wikipedia.SOURCE):
                    max_len, words = req.get('max_len', gen_wikipedia.MAX_LEN), req.get('words', 1)
                    min_len = req.get('min_len', gen_wikipedia.MIN_LEN)
                    if not (all(isinstance(v, int) and not isinstance(v, bool) for v in (min_len, max_len, words))
                            and 2 <= min_len <= max_len <= 12 and 1 <= words <= 3):
                        raise C.EditError('בקשה לא תקינה')
                    stats = gen_wikipedia.stats(gen_wikipedia.cached_source(), rows, gen_wikipedia.read_freq(),
                                                max_len=max_len, words=words, min_len=min_len)
                self._send(200, {'items': list(gen_wikipedia.read_preview().values()), 'stats': stats}, origin)
                return
            elif action == 'run' and req.get('tool', 'wikipedia') == 'wikipedia':   # ▶ add-wikipedia --preview
                if not os.path.exists(gen_wikipedia.SOURCE):
                    raise C.EditError('קובץ המקור של ויקיפדיה חסר')
                o = run_options(req)
                if o['min_len'] > o['max_len']:
                    raise C.EditError('האורך המזערי גדול מהמרבי')
                _tool_run.start(o['category'], o['count'], o['max_len'], o['words'], o['min_len'])
                result = _tool_run.progress()
            elif action == 'run' and req.get('tool') == 'hints':                    # 🛠 write-hints
                count, model = req.get('count'), req.get('model', 'sonnet')
                if (not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 10000
                        or model not in HINT_MODELS or not all(isinstance(req.get(k, False), bool) for k in ('random', 'redo'))):
                    raise C.EditError('ערך לא תקין')
                args = [HINTS_TOOL, '--count', str(count), '--model', model]
                args += ['--random'] * bool(req.get('random')) + ['--redo'] * bool(req.get('redo'))
                _tool_run.start_tool('hints', args, f'▶ רמזים מוכנים · {count} · {model}'
                                     + (' · אקראי' if req.get('random') else '') + (' · מחדש' if req.get('redo') else ''),
                                     {'count': count, 'model': model})
                result = _tool_run.progress()
            elif action == 'run' and req.get('tool') == 'review':                   # 🛠 review-answers
                _tool_run.start_tool('review', [REVIEW_TOOL], '▶ הצעות כתיב', {})
                result = _tool_run.progress()
            elif action == 'run' and req.get('tool') == 'wikidata':                 # 🛠 wikidata-download
                only = req.get('only', [])
                names = wikidata_categories()
                if not isinstance(only, list) or not all(isinstance(x, str) and x in names for x in only):
                    raise C.EditError('קטגוריה לא מוכרת')
                only = [n for n in names if n in only]          # the script's order, once each
                args = [WIKIDATA_TOOL] + (['--only', ','.join(only)] if only else [])
                _tool_run.start_tool('wikidata', args, '▶ מועמדים מוויקינתונים · ' + (', '.join(only) if only else 'כל הקטגוריות'),
                                     {'only': only})
                result = _tool_run.progress()
            elif action == 'run' and req.get('tool') == 'newspaper':                # 🛠 build-collection (solved puzzles)
                unfinished = req.get('include_unfinished', False)
                if not isinstance(unfinished, bool):
                    raise C.EditError('ערך לא תקין')
                _tool_run.start_tool('newspaper', [BUILD_TOOL] + ['--include-unfinished'] * unfinished,
                                     '▶ ייבוא תשבצים פתורים' + (' · גם לא גמורים' if unfinished else ''),
                                     {'include_unfinished': unfinished})
                result = _tool_run.progress()
            elif action == 'run':
                raise C.EditError('כלי לא מוכר')
            elif action == 'tools':        # 🛠 the tools page: what each tool would work on
                rows = C.read(C.PATH)
                pending = len(gen_hints.pending(rows, gen_hints.read()))
                have = collections.Counter(r['category'] for r in gen_wikidata.read_candidates())
                done = C.read_imported()
                new = [{'name': p['name'], 'unsolved': p['unsolved'], 'pairs': len(p['pairs'])}
                       for p in C.puzzle_files(C.PUZZLES) if p['name'] not in done]
                self._send(200, {'hints_pending': pending, 'pairs': len(rows),
                                 'suggestions': len(gen_review.current(rows)),
                                 'wikidata': [{'category': n, 'count': have.get(n, 0)} for n in wikidata_categories()],
                                 'newspaper': {'folder': C.PUZZLES.replace(os.path.expanduser('~'), '~', 1), 'new': new}},
                           origin)
                return
            elif action == 'lengths':      # 📊 answer lengths, desired against actual
                with _lengths_lock:       # the first count takes ~20 s: once
                    report = gen_lengths.report(C.read(C.PATH))
                self._send(200, report, origin)
                return
            elif action == 'progress':
                since = req.get('since', 0)
                if not isinstance(since, int) or since < 0:
                    raise C.EditError('בקשה לא תקינה')
                self._send(200, _tool_run.progress(since), origin)
                return
            elif action == 'run_log':      # 🛠 an earlier run's output
                index = req.get('index')
                if not isinstance(index, int) or isinstance(index, bool):
                    raise C.EditError('בקשה לא תקינה')
                self._send(200, {'lines': _tool_run.past_log(index)}, origin)
                return
            elif action == 'stop':
                result = {'stopped': _tool_run.stop()}
            elif action == 'adopt':
                result = {'row': gen_wikipedia.adopt(text['answer'], text['clue'], written=text.get('new_answer'))}
            elif action == 'reject_waiting':
                gen_wikipedia.reject_waiting(text['answer'])
                result = {}
            # 🧩 Expanding the collection (the filter in collection.html)
            elif action == 'expandable':
                self._send(200, {'clues': gen_expand.expandable(C.read(C.PATH))}, origin)
                return
            elif action == 'expand':       # 🔎 more answers for a clue (Claude, then Wikipedia)
                seen = req.get('seen', [])
                if not isinstance(seen, list) or len(seen) > 100 or not all(isinstance(x, str) and len(x) <= 40 for x in seen):
                    raise C.EditError('בקשה לא תקינה')
                try:
                    found, note, cost = gen_expand.suggest(text['clue'], C.read(C.PATH),
                                                           lambda *a: run_claude(*a), seen)
                except (RuntimeError, subprocess.TimeoutExpired, ValueError) as e:
                    self._send(502, {'error': f'הבקשה ל-Claude נכשלה: {str(e)[:200]}'}, origin)
                    return
                print(f'expand: {text["clue"]} → {len(found)} (${cost:.3f})', file=sys.stderr)
                self._send(200, {'suggestions': found, 'note': note, 'cost': cost}, origin)
                return
            elif action == 'expand_done':  # ✔ סיימתי (on: false brings it back)
                done = req.get('on', True)
                if not isinstance(done, bool) or not gen_expand.clean(text['clue']):
                    raise C.EditError('בקשה לא תקינה')
                gen_expand.set_done(text['clue'], done)
                result = {}
            elif action == 'unwanted':
                word = blocklists.normalize(C.grid_form(text['answer']))
                if not word or not isinstance(req.get('on'), bool):
                    raise C.EditError('בקשה לא תקינה')
                if req['on']:
                    blocklists.append(word, f'אוסף {time.strftime("%Y-%m-%d")}')
                else:
                    blocklists.remove(word)
                result = {'answer': word, 'unwanted': req['on']}
            else:
                self._send(400, {'error': 'unknown action'}, origin)
                return
        except C.EditError as e:
            self._send(409, {'error': str(e)}, origin)
            return
        except KeyError:
            self._send(400, {'error': 'bad request'}, origin)
            return
        except OSError as e:
            self._send(500, {'error': f'could not write: {e}'}, origin)
            return
        with _words_lock:
            _words = None          # reload on the next 🎲, even within the same second
        print(f'collection: {action} {text.get("answer", "")} {text.get("clue", "")}'
              f'{" → " + text.get("new_answer", "") + " " + text.get("new_clue", "") if action == "edit" else ""}',
              file=sys.stderr)
        self._send(200, result, origin)

    def log_message(self, fmt, *args):  # keep the console quiet
        pass


if __name__ == '__main__':
    if not shutil.which('claude'):
        sys.exit('claude (Claude Code) was not found on PATH.')
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f'Crossword app + hint helper: open http://{HOST}:{PORT}  (Ctrl+C to stop)', file=sys.stderr)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
