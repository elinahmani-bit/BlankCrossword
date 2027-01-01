"""Prepared hints for generated puzzles.

Each collection pair (answer, clue) gets two hints written once by Claude
(tools/write-hints.py): a nudge (the field or kind of answer) and a stronger
hint (from a different angle). They are kept in data/hints.tsv; the helper
sends a generated puzzle's hints with it, and 💡 shows them without a live
call. The prompt is docs/prompts/hints.md, so it can be edited.
"""

import csv
import datetime
import os
import re
import threading

from . import collection

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the repository (helper/generator/ is two levels down)
PATH = os.path.join(ROOT, 'data', 'hints.tsv')
PROMPT = os.path.join(ROOT, 'docs', 'prompts', 'hints.md')
FIELDS = ['answer', 'clue', 'nudge', 'hint', 'date']
MAX_NUDGE = 60
MAX_HINT = 100

SCHEMA = {
    'type': 'object',
    'properties': {
        'items': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {'id': {'type': 'integer'}, 'nudge': {'type': 'string'}, 'hint': {'type': 'string'}},
                'required': ['id', 'nudge', 'hint'],
            },
        },
    },
    'required': ['items'],
}

_lock = threading.Lock()


def key(answer, clue):
    """Pairs are matched by the answer's grid form and the clue (spaces tidied)."""
    return collection.grid_form(answer), ' '.join(str(clue or '').split())


def system_prompt(path=None):
    """The prompt file, without its <!-- comments -->."""
    with open(path or PROMPT, encoding='utf-8') as f:
        return re.sub(r'<!--.*?-->', '', f.read(), flags=re.S).strip()


def read(path=None):
    """{(grid answer, clue): row}"""
    path = path or PATH
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8', newline='') as f:
        return {key(r['answer'], r['clue']): r for r in csv.DictReader(f, delimiter='\t')
                if r.get('nudge') or r.get('hint')}


def write(index, path=None):
    path = path or PATH
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(sorted(index.values(), key=lambda r: (collection.grid_form(r['answer']), r['clue'])))
    os.replace(tmp, path)


def save(answer, clue, nudge, hint, path=None):
    """Set (or, both empty, clear) one pair's hints."""
    with _lock:
        index = read(path)
        k = key(answer, clue)
        nudge, hint = clean(nudge), clean(hint)
        if nudge or hint:
            index[k] = {'answer': answer, 'clue': k[1], 'nudge': nudge, 'hint': hint,
                        'date': datetime.date.today().isoformat()}
        else:
            index.pop(k, None)
        write(index, path)


def move(answer, clue, new_answer, new_clue, path=None):
    """An edited pair keeps its hints: an edit mostly fixes the spelling
    (אוקינוס → אוקיינוס), not the meaning, so the hints stay until edited by
    hand. Hints the new pair already has win. Returns whether any moved."""
    with _lock:
        index = read(path)
        old, new = key(answer, clue), key(new_answer, new_clue)
        if old == new or old not in index or new in index:
            return False
        index[new] = {**index.pop(old), 'answer': new_answer, 'clue': new[1]}
        write(index, path)
        return True


def clean(text):
    return ' '.join(str(text or '').split()).strip('"״')


def leaks(answer, text):
    """The hint gives the answer away: one of its words (3+ letters) appears in
    it, or the whole answer as one of its words."""
    letters = collection.grid_form(text)
    words = [collection.grid_form(w) for w in re.split(r'[\s\-]+', answer)]
    hint_words = {collection.grid_form(w) for w in re.split(r'[^א-ת׳״\'"]+', text) if w}
    if collection.grid_form(answer) in hint_words:
        return True
    return any(len(w) >= 3 and w in letters for w in words)


def problem(answer, nudge, hint):
    if not nudge or not hint:
        return 'missing'
    if len(nudge) > MAX_NUDGE or len(hint) > MAX_HINT:
        return 'too long'
    if leaks(answer, nudge) or leaks(answer, hint):
        return 'contains the answer'
    return None


def pending(rows, index):
    """The collection pairs without hints yet, each once."""
    seen, out = set(), []
    for r in rows:
        k = key(r['answer'], r['clue'])
        if k not in index and k not in seen:
            seen.add(k)
            out.append(r)
    return out


def user_prompt(rows):
    lines = ['Items (id. answer — clue):']
    lines += [f'{i}. {r["answer"]} — {" ".join(r["clue"].split())}' for i, r in enumerate(rows)]
    return '\n'.join(lines)


def write_hints(rows, run, batch=50, path=None, log=print):
    """Ask Claude for the rows' hints, a batch at a time, saving after each.
    Returns (written, failed, cost); failed = [(row, reason)], retried next run."""
    system = system_prompt()
    written, failed, total = [], [], 0.0
    for start in range(0, len(rows), batch):
        part = rows[start:start + batch]
        data, cost = run(system, user_prompt(part), SCHEMA)
        total += cost or 0
        replies = {item['id']: item for item in data.get('items', []) if isinstance(item.get('id'), int)}
        good = []
        for i, r in enumerate(part):
            item = replies.get(i)
            if item is None:
                failed.append((r, 'no reply'))
                continue
            nudge, hint = clean(item.get('nudge')), clean(item.get('hint'))
            why = problem(r['answer'], nudge, hint)
            if why:
                failed.append((r, f'{why}: {nudge} | {hint}'))
            else:
                good.append((r, nudge, hint))
        with _lock:
            index = read(path)
            today = datetime.date.today().isoformat()
            for r, nudge, hint in good:
                k = key(r['answer'], r['clue'])
                index[k] = {'answer': r['answer'], 'clue': k[1], 'nudge': nudge, 'hint': hint, 'date': today}
            write(index, path)
        written += good
        log(f'  batch {start // batch + 1} of {(len(rows) + batch - 1) // batch}: {len(good)} of {len(part)} written, ${cost or 0:.3f}')
    return written, failed, total


def puzzle_hints(filled, clues, index):
    """{'row|line|k': [nudge, hint]} for a generated puzzle's clues that have hints."""
    from .clues import keyed_slots
    out = {}
    for k, slot in keyed_slots(clues):
        row = index.get(key(filled[slot], clues[slot]))
        if row:
            out[k] = [row['nudge'], row['hint']]
    return out
