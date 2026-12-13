#!/usr/bin/env python3
"""Build the word-and-clue collection (data/collection.tsv) from solved puzzles.

    python3 tools/build-collection.py [--puzzles FOLDER]

Reads every newspaper puzzle in the folder (default ~/Insync/Crosswords) and
keeps each fully solved answer with its clue. Puzzles made by 🎲 (they carry a
solution) are skipped: their clues are AI-written. Rows that are the same
answer and clue (a clue repeated in another week) are kept once, with the
first puzzle as its source. See generator/collection.py for the format.
"""

import argparse
import collections
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generator import collection  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--puzzles', default=collection.PUZZLES)
    parser.add_argument('--out', default=collection.PATH)
    args = parser.parse_args()

    pairs = collection.solved_pairs(args.puzzles)
    rows, seen = [], set()
    for answer, clue, where in pairs:
        if (answer, clue) not in seen:
            seen.add((answer, clue))
            rows.append({'answer': answer, 'clue': clue, 'source': 'puzzle', 'where': where})
    rows.sort(key=lambda r: (len(r['answer']), r['answer'], r['clue']))
    collection.write(rows, args.out)

    answers = collections.Counter(r['answer'] for r in rows)
    by_len = collections.Counter(len(a) for a in answers)
    print(f'{len(pairs)} solved words → {len(rows)} answer/clue pairs, {len(answers)} distinct answers '
          f'({sum(1 for n in answers.values() if n > 1)} with more than one clue)')
    print('answers by length: ' + ' · '.join(f'{n}: {by_len[n]}' for n in sorted(by_len)))
    print(f'written to {args.out}')


if __name__ == '__main__':
    main()
