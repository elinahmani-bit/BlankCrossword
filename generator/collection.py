"""The word-and-clue collection: answers that already have a good clue.

A generated puzzle is built only from these answers, so every answer comes
with a real clue instead of one written from scratch.

File: data/collection.tsv (git-ignored: newspaper clues aren't ours to publish)
    answer<TAB>clue<TAB>source<TAB>where
  - answer: as in the grid: Hebrew letters only, no spaces, no final letter forms
  - clue:   the clue, as printed
  - source: 'puzzle' (a solved newspaper puzzle) or 'wikipedia' (tools/add-wikipedia.py)
  - where:  for puzzles, the file and line ("2025-10-31 א"); for Wikipedia, the article title
One row per (answer, clue) pair; an answer may have several clues.
"""

import csv
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'collection.tsv')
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
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def sorted_rows(rows):
    """Rows in the file's order: by answer length, answer, clue."""
    return sorted(rows, key=lambda r: (len(r['answer']), r['answer'], r['clue']))
