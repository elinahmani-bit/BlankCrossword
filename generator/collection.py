"""The word-and-clue collection: answers that already have a good clue.

A generated puzzle is built only from these answers, so every answer comes
with a real clue instead of one written from scratch.

File: data/collection.tsv (git-ignored: newspaper clues aren't ours to publish)
    answer<TAB>clue<TAB>source<TAB>where
  - answer: as in the grid: Hebrew letters only, no spaces, no final letter forms
  - clue:   the clue, as printed
  - source: 'puzzle'    imported from a solved newspaper puzzle (tools/build-collection.py)
            'wikipedia' added by tools/add-wikipedia.py
            'manual'    added in the editor
  - where:  the puzzle file and line ("2025-10-31 א"), the Wikipedia article
            title, or the date it was added in the editor
One row per (answer, clue) pair; an answer may have several clues.

The collection is the master copy. Each solved puzzle is imported once, and
its name recorded in data/imported-puzzles, so later imports skip it: edits
made in the editor (collection.html, through the helper) are never
overwritten. A deleted Wikipedia row is recorded in data/wikipedia-skipped.tsv,
so it is never picked again.
"""

import csv
import datetime
import glob
import json
import os
import re
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'collection.tsv')
IMPORTED = os.path.join(ROOT, 'data', 'imported-puzzles')
PUZZLES = os.path.expanduser('~/Insync/Crosswords')
FIELDS = ['answer', 'clue', 'source', 'where']
FINALS = str.maketrans('םןץףך', 'מנצפכ')
ANSWER_RE = re.compile(r'^[א-ת]{2,14}$')


def is_generated(data):
    """Puzzles made by 🎲 carry their solution; their clues already come from the collection."""
    return 'generated' in data or 'solution' in data


def word_answers(word):
    """A saved word's answers, without final letters: its 'answers' list when
    set, else the grid's answer."""
    answers = word.get('answers')
    if isinstance(answers, list) and answers:
        found = [''.join(str(a).split()).translate(FINALS) for a in answers]
    else:
        found = [str(word.get('answer', '')).translate(FINALS)]
    return list(dict.fromkeys(found))


def puzzle_files(folder=PUZZLES):
    """The newspaper puzzles in the folder, oldest name first:
    [{'name', 'pairs': [(answer, clue, where)], 'unsolved': count}].
    'unsolved' counts words without a full answer or a clue; their pairs are
    left out. A word's 'answers' (set with Ctrl+E in the app: a fuller spelling, or
    more answers to the same clue) replace the grid's answer. Generated puzzles and files that aren't puzzles are skipped."""
    puzzles = []
    for path in sorted(glob.glob(os.path.join(folder, '*.json'))):
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or is_generated(data) or not data.get('horizontal'):
            continue
        name = os.path.splitext(os.path.basename(path))[0]
        pairs, unsolved = [], 0
        for kind in ('horizontal', 'vertical'):
            for entry in data.get(kind, []):
                for word in entry.get('words', []):
                    clue = ' '.join(str(word.get('clue', '')).split())
                    answers = [a for a in word_answers(word) if ANSWER_RE.match(a)]
                    if answers and clue:
                        where = f"{name} {entry.get('label', '')}".strip()
                        pairs.extend((answer, clue, where) for answer in answers)
                    else:
                        unsolved += 1
        puzzles.append({'name': name, 'pairs': pairs, 'unsolved': unsolved})
    return puzzles


def read_imported(path=None):
    """Names of the puzzles already imported."""
    path = path or IMPORTED
    if not os.path.exists(path):
        return set()
    with open(path, encoding='utf-8') as f:
        return {line.split('\t', 1)[0].strip() for line in f if line.strip() and not line.startswith('#')}


def record_imported(names_and_counts, path=None):
    """names_and_counts: (puzzle name, pairs added)."""
    path = path or IMPORTED
    new = not os.path.exists(path)
    today = datetime.date.today().isoformat()
    with open(path, 'a', encoding='utf-8') as f:
        if new:
            f.write('# Puzzles imported into the collection (name<TAB>date<TAB>pairs added).\n'
                    '# tools/build-collection.py skips them; delete a line to import that puzzle again.\n')
        for name, count in names_and_counts:
            f.write(f'{name}\t{today}\t{count}\n')


def import_puzzles(folder=PUZZLES, path=None, imported_path=None, include_unfinished=False):
    """Add the pairs of puzzles not imported before. A puzzle with unsolved
    words waits until it is finished (unless include_unfinished).
    Returns (imported: [(name, added)], waiting: [(name, unsolved)])."""
    path = path or PATH
    done = read_imported(imported_path)
    with _lock:
        rows = read(path)
        have = {(r['answer'], r['clue']) for r in rows}
        imported, waiting = [], []
        for puzzle in puzzle_files(folder):
            if puzzle['name'] in done:
                continue
            if puzzle['unsolved'] and not include_unfinished:
                waiting.append((puzzle['name'], puzzle['unsolved']))
                continue
            added = 0
            for answer, clue, where in puzzle['pairs']:
                if (answer, clue) not in have:
                    have.add((answer, clue))
                    rows.append({'answer': answer, 'clue': clue, 'source': 'puzzle', 'where': where})
                    added += 1
            imported.append((puzzle['name'], added))
        if imported:
            write(sorted_rows(rows), path)
            record_imported(imported, imported_path)
    return imported, waiting


def read(path=PATH):
    """The collection's rows, as dicts with FIELDS."""
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def write(rows, path=PATH):
    """Write the rows (atomically: a reader never sees a half-written file)."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.collection-', suffix='.tmp')
    try:
        # mkstemp makes the file private (0600): keep the old file's mode, or the usual one
        if os.path.exists(path):
            mode = os.stat(path).st_mode & 0o777
        else:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        os.chmod(tmp, mode)
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def sorted_rows(rows):
    """Rows in the file's order: by answer length, answer, clue."""
    return sorted(rows, key=lambda r: (len(r['answer']), r['answer'], r['clue']))


# ----- Editing (used by the helper's /collection endpoint) -----

_lock = threading.Lock()
MAX_CLUE_LEN = 100


class EditError(ValueError):
    """A request the collection can't apply (shown to the user as is, in Hebrew)."""


def clean_clue(clue):
    clue = ' '.join(str(clue or '').split())
    if not clue:
        raise EditError('חסרה הגדרה')
    if len(clue) > MAX_CLUE_LEN:
        raise EditError(f'ההגדרה ארוכה מדי (עד {MAX_CLUE_LEN} תווים)')
    if '/' in clue:
        raise EditError('אין להשתמש ב-/ בהגדרה (מפריד בין הגדרות)')
    return clue


def clean_answer(answer):
    answer = str(answer or '').replace(' ', '').strip().translate(FINALS)
    if not re.match(r'^[א-ת]{2,12}$', answer):
        raise EditError('התשובה צריכה להיות 2–12 אותיות עבריות')
    return answer


def _find(rows, answer, clue):
    for i, row in enumerate(rows):
        if row['answer'] == answer and row['clue'] == clue:
            return i
    raise EditError('הרשומה לא נמצאה (אולי השתנתה בינתיים; רעננו את הדף)')


def _forget(row, skipped_path):
    """Remember that a Wikipedia word was taken out, so no later run picks it again.
    (Puzzle rows need nothing: a puzzle is imported only once.)"""
    if row['source'] == 'wikipedia':
        from . import wikipedia
        wikipedia.append_skipped([(row['answer'], 'deleted in the editor', row['where'])],
                                 skipped_path or wikipedia.SKIPPED)


def add(answer, clue, path=None):
    """Add a new pair (source 'manual'). Returns the new row."""
    answer, clue = clean_answer(answer), clean_clue(clue)
    path = path or PATH
    with _lock:
        rows = read(path)
        if any(r['answer'] == answer and r['clue'] == clue for r in rows):
            raise EditError('הצמד הזה כבר קיים באוסף')
        row = {'answer': answer, 'clue': clue, 'source': 'manual',
               'where': f'נוסף {datetime.date.today().isoformat()}'}
        write(sorted_rows(rows + [row]), path)
    return row


def edit(answer, clue, new_answer, new_clue, path=None, skipped_path=None):
    """Change a pair. Returns the changed row."""
    new_answer, new_clue = clean_answer(new_answer), clean_clue(new_clue)
    path = path or PATH
    with _lock:
        rows = read(path)
        i = _find(rows, answer, clue)
        row = dict(rows[i])
        if (new_answer, new_clue) == (answer, clue):
            return row
        if any(r['answer'] == new_answer and r['clue'] == new_clue for r in rows):
            raise EditError('הצמד הזה כבר קיים באוסף')
        if new_answer != answer:
            _forget(row, skipped_path)     # a Wikipedia word must not be picked again
        row['answer'], row['clue'] = new_answer, new_clue
        rows[i] = row
        write(sorted_rows(rows), path)
    return row


def delete(answer, clue, path=None, skipped_path=None):
    """Delete a pair. Returns the number of pairs left for the answer."""
    path = path or PATH
    with _lock:
        rows = read(path)
        row = rows.pop(_find(rows, answer, clue))
        _forget(row, skipped_path)
        write(rows, path)
    return sum(1 for r in rows if r['answer'] == answer)
