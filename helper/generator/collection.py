"""The word-and-clue collection: answers that already have a good clue.

A generated puzzle is built only from these answers, so every answer comes
with a real clue instead of one written from scratch.

File: data/collection.tsv (git-ignored: newspaper clues aren't ours to publish)
    answer<TAB>clue<TAB>source<TAB>where
  - answer: as normally written: final letters, and where needed spaces,
            geresh/gershayim (' ") and hyphens ("קב ונקי", "ג'מייקה").
            grid_form() gives it as in the grid ("קבונקי", "גמייקה"): the
            generator, the word lists and duplicate checks use that form.
  - clue:   the clue, as printed
  - source: 'puzzle'    imported from a solved newspaper puzzle (tools/build-collection.py)
            'wikipedia' added by tools/add-wikipedia.py
            'manual'    added in the editor
            'wikidata'  picked in the candidates page (generator/wikidata.py)
  - where:  the puzzle file and line ("2025-10-31 א"), the Wikipedia article
            title, or the date it was added in the editor
One row per (answer, clue) pair, by grid form; an answer may have several clues.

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

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the repository (helper/generator/ is two levels down)
PATH = os.path.join(ROOT, 'data', 'collection.tsv')
IMPORTED = os.path.join(ROOT, 'data', 'imported-puzzles')
PUZZLES = os.path.expanduser('~/Insync/Crosswords')
FIELDS = ['answer', 'clue', 'source', 'where']
FINALS = str.maketrans('םןץףך', 'מנצפכ')
ANSWER_RE = re.compile(r'^[א-ת]{2,14}$')          # an answer's grid form
FINAL_OF = dict(zip('מנצפכ', 'םןץףך'))
# The written form: Hebrew letters (with finals), ' and " inside words, single
# spaces or hyphens between words
WRITTEN_RE = re.compile(r'''^[א-ת]['"א-ת]*(?:[ -][א-ת]['"א-ת]*)*$''')


def grid_form(answer):
    """The answer as in the grid: letters only, no final forms ("קב ונקי" → "קבונקי")."""
    return re.sub('[^א-ת]', '', str(answer)).translate(FINALS)


def with_final(word):
    """A final form for the word's last letter ("אבירמ" → "אבירם")."""
    return word[:-1] + FINAL_OF.get(word[-1], word[-1]) if word else word


def written_form(text):
    """Tidy a written answer: Hebrew geresh/gershayim/maqaf as ' " -, single
    spaces, none around a hyphen. A bare grid form (no finals, no separators)
    gets a final letter. Returns '' if it isn't a valid answer."""
    text = str(text or '').translate(str.maketrans('׳״־`’”', '\'"-\'\'"'))
    text = re.sub(r'\s*-\s*', '-', ' '.join(text.split()))
    if not WRITTEN_RE.match(text) or not ANSWER_RE.match(grid_form(text)):
        return ''
    if text == grid_form(text):
        text = with_final(text)
    return text


def is_generated(data):
    """Puzzles made by 🎲 carry their solution; their clues already come from the collection."""
    return 'generated' in data or 'solution' in data


def word_answers(word):
    """A saved word's valid answers, written (see written_form): its 'answers'
    list when set, else the grid's answer."""
    answers = word.get('answers')
    if not (isinstance(answers, list) and answers):
        answers = [word.get('answer', '')]
    found = [written_form(a) for a in answers]
    return list(dict.fromkeys(a for a in found if a))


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
                    answers = word_answers(word)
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
        have = {(grid_form(r['answer']), r['clue']) for r in rows}
        imported, waiting = [], []
        for puzzle in puzzle_files(folder):
            if puzzle['name'] in done:
                continue
            if puzzle['unsolved'] and not include_unfinished:
                waiting.append((puzzle['name'], puzzle['unsolved']))
                continue
            added = 0
            for answer, clue, where in puzzle['pairs']:
                if (grid_form(answer), clue) not in have:
                    have.add((grid_form(answer), clue))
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
    """Rows in the file's order: by the grid form's length, grid form, answer, clue."""
    def key(row):
        grid = grid_form(row['answer'])
        return len(grid), grid, row['answer'], row['clue']
    return sorted(rows, key=key)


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
    """The written answer, tidied (see written_form)."""
    written = written_form(answer)
    if not written or len(grid_form(written)) > 12:
        raise EditError("התשובה צריכה להיות 2–12 אותיות עבריות (מותר רווח, מקף, ' ו-\")")
    return written


def _taken(rows, answer, clue, skip=None):
    """Is there a pair with this grid form and clue (other than rows[skip])?"""
    grid = grid_form(answer)
    return any(i != skip and r['clue'] == clue and grid_form(r['answer']) == grid
               for i, r in enumerate(rows))


def _find_row(rows, answer, clue):
    return rows[_find(rows, answer, clue)]


def _find(rows, answer, clue):
    for i, row in enumerate(rows):
        if row['answer'] == answer and row['clue'] == clue:
            return i
    raise EditError('הרשומה לא נמצאה (אולי השתנתה בינתיים; רעננו את הדף)')


def _forget(row, skipped_path):
    """Remember that a Wikipedia or Wikidata word was taken out, so it isn't
    offered again. (Puzzle rows need nothing: a puzzle is imported only once.)"""
    if row['source'] == 'wikidata':
        from . import wikidata
        category, original = wikidata.parse_where(row['where'])
        wikidata.reject(original or row['answer'], category)
    if row['source'] == 'wikipedia':
        from . import wikipedia
        wikipedia.append_skipped([(grid_form(row['answer']), 'deleted in the editor', row['where'])],
                                 skipped_path or wikipedia.SKIPPED)


def add(answer, clue, path=None):
    """Add a new pair (source 'manual'). Returns the new row."""
    added, _ = add_many(answer, clue, path)
    return added[0]


def add_many(answers, clue, path=None, source='manual', where=None):
    """Add one clue with several answers, separated by commas ("גאז, ראפ").
    Answers already paired with the clue are skipped. Returns (the new rows,
    the answers that were already there); raises EditError if an answer is
    invalid (nothing is added then) or all of them were already there."""
    clue = clean_clue(clue)
    written = []
    for part in str(answers or '').split(','):
        if part.strip():
            answer = clean_answer(part)
            if grid_form(answer) not in {grid_form(a) for a in written}:
                written.append(answer)
    if not written:
        raise EditError('חסרה תשובה')
    path = path or PATH
    with _lock:
        rows = read(path)
        existing = [a for a in written if _taken(rows, a, clue)]
        where = where or f'נוסף {datetime.date.today().isoformat()}'
        added = [{'answer': a, 'clue': clue, 'source': source, 'where': where}
                 for a in written if a not in existing]
        if not added:
            raise EditError('הצמד הזה כבר קיים באוסף' if len(existing) == 1 else 'כל הצמדים האלה כבר קיימים באוסף')
        write(sorted_rows(rows + added), path)
    return added, existing


def edit(answer, clue, new_answer, new_clue, path=None, skipped_path=None):
    """Change a pair. Returns (the changed row, how many other pairs were
    respelled): a new spelling of the same answer (same grid form, same clue)
    applies to all its pairs."""
    new_answer, new_clue = clean_answer(new_answer), clean_clue(new_clue)
    path = path or PATH
    if new_clue == clue and new_answer != answer and grid_form(new_answer) == grid_form(answer):
        _find(read(path), answer, clue)
        changed = respell(answer, new_answer, path)
        return {**_find_row(read(path), new_answer, clue)}, changed - 1
    with _lock:
        rows = read(path)
        i = _find(rows, answer, clue)
        row = dict(rows[i])
        if (new_answer, new_clue) == (answer, clue):
            return row, 0
        if _taken(rows, new_answer, new_clue, skip=i):
            raise EditError('הצמד הזה כבר קיים באוסף')
        if grid_form(new_answer) != grid_form(answer) and row['source'] != 'wikidata':
            _forget(row, skipped_path)     # a Wikipedia word must not be picked again (a new spelling is fine)
        if grid_form(new_answer) != grid_form(answer) and row['source'] == 'wikidata':
            # The item stays hidden from the candidates: 'where' keeps its Wikidata name
            from . import wikidata
            category, original = wikidata.parse_where(row['where'])
            row['where'] = wikidata.where_for(category, original or answer, new_answer)
        row['answer'], row['clue'] = new_answer, new_clue
        rows[i] = row
        write(sorted_rows(rows), path)
    return row, 0


def respell(answer, new_answer, path=None):
    """Write an answer differently in all its pairs ("קבונקי" → "קב ונקי"); the
    grid form must stay the same. Returns the number of pairs changed."""
    new_answer = clean_answer(new_answer)
    if grid_form(new_answer) != grid_form(answer):
        raise EditError('כתיב חדש צריך להיות אותן אותיות בתשבץ')
    path = path or PATH
    with _lock:
        rows = read(path)
        changed = 0
        for row in rows:
            if row['answer'] == answer:
                row['answer'] = new_answer
                changed += 1
        if not changed:
            raise EditError('התשובה לא נמצאה (אולי השתנתה בינתיים; רעננו את הדף)')
        write(sorted_rows(rows), path)
    return changed


def delete(answer, clue, path=None, skipped_path=None, forget=True):
    """Delete a pair. Returns the number of pairs left for the answer (by grid
    form). forget=False: a Wikipedia or Wikidata word may be offered again
    (↩ back to the Wikidata candidates)."""
    path = path or PATH
    with _lock:
        rows = read(path)
        row = rows.pop(_find(rows, answer, clue))
        if forget:
            _forget(row, skipped_path)
        write(rows, path)
    return sum(1 for r in rows if grid_form(r['answer']) == grid_form(answer))
