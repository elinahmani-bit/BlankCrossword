"""Clues for a filled puzzle, taken from the collection, and the definitions text.

Every answer in a generated puzzle comes from the collection (solved newspaper
puzzles, see collection.py), so it already has a real clue. An answer with
several clues gets one of them at random.

definitions_text() lays the clues out like the newspaper, so the app's parser
(definitions.js) reads them unchanged:
    אופקי:
    א. clue / clue
    ...
    אנכי:
    1. clue / clue
"""

import random
import re

ROW_LABELS = 'אבגדהוזחטיכל'
FINAL_OF = dict(zip('מנצפכ', 'םןץףך'))
# Text the parser could take for a line label ("ב." or "3."): such a clue is
# only used when the answer has no other clue
LABEL_LIKE = re.compile(r'(^|[\s,(])([א-ת]|\d{1,2})\s?\.')


def with_final(word):
    """The answer as normally written: a final form for its last letter."""
    return word[:-1] + FINAL_OF.get(word[-1], word[-1]) if word else word


def line_label(slot):
    return ROW_LABELS[slot.line] if slot.kind == 'row' else str(slot.line + 1)


def ordered_slots(filled):
    """Rows (א-ל) then columns (1-12); within a line, in reading order."""
    return sorted(filled, key=lambda s: (s.kind != 'row', s.line, s.start))


def clue_index(rows):
    """{answer as in the grid: [clue, ...]} from collection rows."""
    from .collection import grid_form
    index = {}
    for row in rows:
        clues = index.setdefault(grid_form(row['answer']), [])
        if row['clue'] not in clues:
            clues.append(row['clue'])
    return index


def source_label(row):
    """Where a pair came from, for the player's curiosity, without giving the
    answer away (a Wikipedia title or a Wikidata name often is the answer):
    "תשבץ 2025-07-11", "ויקינתונים · עופות", "ויקיפדיה", "נוסף ידנית"."""
    source, where = row.get('source', ''), row.get('where', '')
    if source == 'puzzle':
        return f'תשבץ {where.split()[0]}' if where else 'תשבץ'
    if source == 'wikidata':
        category = where.replace('ויקינתונים:', '', 1).split(' · ')[0].strip()
        return f'ויקינתונים · {category}' if category else 'ויקינתונים'
    return {'wikipedia': 'ויקיפדיה', 'manual': 'נוסף ידנית'}.get(source, source)


def source_index(rows):
    """{(answer as in the grid, clue): source label} from collection rows;
    the first row of a pair wins."""
    from .collection import grid_form
    index = {}
    for row in rows:
        index.setdefault((grid_form(row['answer']), row['clue']), source_label(row))
    return index


def keyed_slots(clues):
    """('row|line|k', slot) for the k-th clue of each line, in the order
    definitions_text writes them (the app keys its list the same way)."""
    count = {}
    for slot in ordered_slots(clues):
        k = count.get((slot.kind, slot.line), 0)
        count[(slot.kind, slot.line)] = k + 1
        yield f'{slot.kind}|{slot.line}|{k}', slot


def clue_sources(filled, clues, sources):
    """{'row|line|k': source label}"""
    out = {}
    for key, slot in keyed_slots(clues):
        label = sources.get((filled[slot], clues[slot]))
        if label:
            out[key] = label
    return out


def shape(answer):
    """The answer's letter counts as printed crosswords give them: "4", "2,4"
    for two words (קב ונקי), "2-6" for a hyphenated name (בן-גוריון). Geresh
    and quotes don't count (צה"ל → "3")."""
    words = re.findall(r'[א-ת]+|[-־]', re.sub(r'[^א-ת\s\-־]', '', answer))
    out = ''
    for part in words:
        if part in '-־':
            out = out.rstrip(',') + '-'
        else:
            out += ('' if not out or out.endswith('-') else ',') + str(len(part))
    return out.strip(',-')


def written_index(rows):
    """{(answer as in the grid, clue): the answer as written} from collection
    rows (קב ונקי for קבונקי); the first row of a pair wins."""
    from .collection import grid_form
    index = {}
    for row in rows:
        index.setdefault((grid_form(row['answer']), row['clue']), row['answer'])
    return index


def clue_shapes(filled, clues, written):
    """{'row|line|k': shape} for every clue (an answer missing from the index:
    its length)"""
    return {key: shape(written.get((filled[slot], clues[slot]), filled[slot])) for key, slot in keyed_slots(clues)}


def pick_clues(filled, index, rng=None):
    """{slot: clue} for a filled puzzle: one of each answer's clues, at random."""
    rng = rng or random.Random()
    clues = {}
    for slot in ordered_slots(filled):
        options = index.get(filled[slot], [])
        safe = [c for c in options if '/' not in c and not LABEL_LIKE.search(c)]
        clues[slot] = rng.choice(safe or options) if options else ''
    return clues


def definitions_text(clues):
    """The definitions text for {slot: clue}, in the newspaper's layout."""
    lines = {'row': {}, 'col': {}}
    for slot in ordered_slots(clues):
        lines[slot.kind].setdefault(slot.line, []).append(clues[slot] or '?')
    out = ['אופקי:']
    out += [f'{ROW_LABELS[r]}. ' + ' / '.join(lines['row'][r]) for r in sorted(lines['row'])]
    out += ['', 'אנכי:']
    out += [f'{c + 1}. ' + ' / '.join(lines['col'][c]) for c in sorted(lines['col'])]
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    # python3 -m generator.clues [seed]: generate a puzzle, print its answers
    # and clues, and save it to data/samples/ (load it with 📂 טען → ממיקום אחר).
    import json
    import os
    import sys
    from . import collection
    from . import fill as F

    seed = int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10 ** 6)
    rng = random.Random(seed)
    rows = collection.read()
    pat, filled, _ = F.generate_filled(F.WordList.from_answers(collection.grid_form(r['answer']) for r in rows), rng)
    clues = pick_clues(filled, clue_index(rows), rng)
    for s in ordered_slots(clues):
        print(f'{line_label(s):>2} {with_final(filled[s]):12} {clues[s]}')
    path = os.path.join(collection.ROOT, 'data', 'samples', f'seed-{seed}.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'version': 2, 'grid': ['_' * len(row) for row in pat],   # blank: to be solved
                   'solution': F.solution_rows(pat, filled),
                   'definitions': definitions_text(clues), 'generated': {'seed': seed}},
                  f, ensure_ascii=False, indent=2)
    print(f'\nseed {seed}: {len(clues)} clues · saved {path}')
