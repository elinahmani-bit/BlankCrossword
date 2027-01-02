"""Answer lengths: the mix a generated grid asks for (desired) against the mix
of the collection's usable answers (actual).

Desired: the word slots of PATTERNS grid patterns made by pattern.generate
(seed fixed, so the numbers are stable), per length. It takes about 20
seconds, so it is cached in data/length-demand.json, keyed by a hash of
pattern.py: a change to the grid rules counts again.

Actual: the distinct grid forms of the collection, without the words in the
lists (blocked / unwanted): what the filler can use.

To add: how many answers of each length would bring every length to its
desired share without removing any (the most over-supplied length sets the
total).
"""

import collections
import hashlib
import json
import os
import random

from . import blocklists, collection, pattern

PATTERNS = 300
SEED = 1
CACHE = os.path.join(collection.ROOT, 'data', 'length-demand.json')
LONGEST = 9     # 9 letters and more are one row


def _rules_hash():
    with open(pattern.__file__, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()[:12] + f'-{PATTERNS}-{SEED}'


def grid_demand(cache=None):
    """{length: slots in all PATTERNS patterns}, and the number of patterns."""
    cache = CACHE if cache is None else cache
    key = _rules_hash()
    try:
        with open(cache, encoding='utf-8') as f:
            saved = json.load(f)
        if saved.get('key') == key:
            return {int(k): v for k, v in saved['slots'].items()}, saved['patterns']
    except (OSError, ValueError, KeyError):
        pass
    rng = random.Random(SEED)
    slots = collections.Counter()
    for _ in range(PATTERNS):
        for s in pattern.slots(pattern.generate(rng)):
            slots[s.length] += 1
    if cache:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, 'w', encoding='utf-8') as f:
            json.dump({'key': key, 'patterns': PATTERNS, 'slots': slots}, f)
    return dict(slots), PATTERNS


def usable_answers(rows, blocked=None):
    blocked = set(blocklists.read_all()) if blocked is None else set(blocked)
    return {collection.grid_form(r['answer']) for r in rows} - blocked


def report(rows, blocked=None, cache=None):
    """{'patterns', 'words_per_puzzle', 'answers', 'rows': [{length, label,
    per_puzzle, desired, answers, actual, per_slot, to_add}]}; desired and
    actual are fractions; the last row is LONGEST letters and more."""
    slots, patterns = grid_demand(cache)
    answers = collections.Counter(min(len(a), LONGEST) for a in usable_answers(rows, blocked))
    demand = collections.Counter()
    for length, n in slots.items():
        demand[min(length, LONGEST)] += n
    lengths = [n for n in range(2, LONGEST + 1) if demand[n] or answers[n]]
    total_slots, total_answers = sum(demand.values()), sum(answers.values())
    desired = {n: demand[n] / total_slots for n in lengths}
    # the smallest collection in which every length has at least its share
    target = max((answers[n] / desired[n] for n in lengths if desired[n]), default=0)
    out = []
    for n in lengths:
        per_puzzle = demand[n] / patterns
        out.append({
            'length': n, 'label': f'{n}+' if n == LONGEST else str(n),
            'per_puzzle': round(per_puzzle, 1),
            'desired': desired[n], 'answers': answers[n],
            'actual': answers[n] / total_answers if total_answers else 0,
            'per_slot': round(answers[n] / per_puzzle) if per_puzzle else None,
            'to_add': max(0, round(desired[n] * target) - answers[n]),
        })
    return {'patterns': patterns, 'words_per_puzzle': round(total_slots / patterns, 1),
            'answers': total_answers, 'rows': out}


def table(rep):
    """The report as text lines, for the terminal."""
    lines = [f'{rep["answers"]:,} usable answers · a grid has about {rep["words_per_puzzle"]} words '
             f'({rep["patterns"]} generated patterns)', '',
             'len  per-grid  desired  actual   answers  per-slot  to-add']
    for r in rep['rows']:
        lines.append(f'{r["label"]:>3}  {r["per_puzzle"]:8}  {100 * r["desired"]:6.1f}%  {100 * r["actual"]:5.1f}%  '
                     f'{r["answers"]:8,}  {r["per_slot"] or 0:8}  {r["to_add"]:6,}')
    lines += ['', 'per-slot: answers of that length for each slot of it in a grid (low: the same words come back)',
              'to-add: to bring every length to its desired share without removing any']
    return lines
