"""The word-and-clue collection: answers that already have a good clue.

A generated puzzle is built only from these answers, so every answer comes
with a real clue instead of one written from scratch.

File: data/collection.tsv (git-ignored: newspaper clues aren't ours to publish)
    answer<TAB>clue<TAB>source<TAB>where
  - answer: as in the grid: Hebrew letters only, no spaces, no final letter forms
  - clue:   the clue, as printed
  - source: 'puzzle'    a solved newspaper puzzle (rebuilt by tools/build-collection.py)
            'edited'    a puzzle row changed in the editor (kept by rebuilds)
            'wikipedia' added by tools/add-wikipedia.py
            'manual'    added in the editor
  - where:  the puzzle file and line ("2025-10-31 א"), the Wikipedia article
            title, or the date it was added in the editor
One row per (answer, clue) pair; an answer may have several clues.

Edits (the editor, collection.html, through the helper) must survive a
rebuild, which recreates the 'puzzle' rows from the puzzles. So a puzzle pair
that is edited or deleted is recorded in data/collection-removed.tsv, and the
rebuild leaves it out; a deleted Wikipedia row is recorded in
data/wikipedia-skipped.tsv, so it is never picked again.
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
REMOVED = os.path.join(ROOT, 'data', 'collection-removed.tsv')
PUZZLES = os.path.expanduser('~/Insync/Crosswords')
FIELDS = ['answer', 'clue', 'source', 'where']
FINALS = str.maketrans('םןץףך', 'מנצפכ')
ANSWER_RE = re.compile(r'^[א-ת]{2,14}$')


def is_generated(data):
    """Puzzles made by 🎲 carry their solution; their clues are AI-written."""
    return 'generated' in data or 'solution' in data


def solved_pairs(folder=PUZZLES):
    """(answer, clue, where) for every fully solved word of the newspaper puzzles in the folder.
    Skips generated puzzles, unfinished answers and words without a clue."""
    pairs = []
    for path in sorted(glob.glob(os.path.join(folder, '*.json'))):
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if is_generated(data):
            continue
        name = os.path.splitext(os.path.basename(path))[0]
        for kind in ('horizontal', 'vertical'):
            for entry in data.get(kind, []):
                for word in entry.get('words', []):
                    answer = str(word.get('answer', '')).translate(FINALS)
                    clue = ' '.join(str(word.get('clue', '')).split())
                    if ANSWER_RE.match(answer) and clue:
                        pairs.append((answer, clue, f"{name} {entry.get('label', '')}".strip()))
    return pairs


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


def read_removed(path=None):
    """{(answer, clue)} of puzzle pairs edited or deleted in the editor."""
    path = path or REMOVED
    if not os.path.exists(path):
        return set()
    with open(path, encoding='utf-8') as f:
        return {tuple(line.rstrip('\n').split('\t')[:2]) for line in f
                if line.strip() and not line.startswith('#') and line.count('\t') >= 1}


def _record_removed(answer, clue, path=None):
    path = path or REMOVED
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8') as f:
        if new:
            f.write('# Puzzle pairs edited or deleted in the editor; tools/build-collection.py leaves them out.\n'
                    '# answer<TAB>clue<TAB>date\n')
        f.write(f'{answer}\t{clue}\t{datetime.date.today().isoformat()}\n')


def _find(rows, answer, clue):
    for i, row in enumerate(rows):
        if row['answer'] == answer and row['clue'] == clue:
            return i
    raise EditError('הרשומה לא נמצאה (אולי השתנתה בינתיים; רעננו את הדף)')


def _forget(row, removed_path, skipped_path):
    """Remember that a row was taken out, so no rebuild or Wikipedia run brings it back."""
    if row['source'] == 'puzzle':
        _record_removed(row['answer'], row['clue'], removed_path)
    elif row['source'] == 'wikipedia':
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


def edit(answer, clue, new_answer, new_clue, path=None, removed_path=None, skipped_path=None):
    """Change a pair. A puzzle row becomes 'edited' and its old pair is recorded
    in collection-removed.tsv. Returns the changed row."""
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
        if row['source'] == 'puzzle':
            _record_removed(answer, clue, removed_path)
            row['source'] = 'edited'
        elif row['source'] == 'wikipedia' and new_answer != answer:
            _forget(row, removed_path, skipped_path)     # the old word must not be picked again
        row['answer'], row['clue'] = new_answer, new_clue
        rows[i] = row
        write(sorted_rows(rows), path)
    return row


def delete(answer, clue, path=None, removed_path=None, skipped_path=None):
    """Delete a pair. Returns the number of pairs left for the answer."""
    path = path or PATH
    with _lock:
        rows = read(path)
        row = rows.pop(_find(rows, answer, clue))
        _forget(row, removed_path, skipped_path)
        write(rows, path)
    return sum(1 for r in rows if r['answer'] == answer)
