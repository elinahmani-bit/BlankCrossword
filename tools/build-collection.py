#!/usr/bin/env python3
"""Build the word-and-clue collection (data/collection.tsv) from solved puzzles.

    python3 tools/build-collection.py [--puzzles FOLDER]

Reads every newspaper puzzle in the folder (default ~/Insync/Crosswords) and
keeps each fully solved answer with its clue. Puzzles made by 🎲 (they carry a
solution) are skipped: their clues are AI-written. Rows that are the same
answer and clue (a clue repeated in another week) are kept once, with the
first puzzle as its source. Rows from other sources (Wikipedia, and rows
added or edited in the editor) are kept as they are, and puzzle pairs edited
or deleted in the editor stay out. See generator/collection.py.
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
    parser.add_argument('--removed', default=collection.REMOVED,
                        help='puzzle pairs edited or deleted in the editor, left out')
    args = parser.parse_args()

    pairs = collection.solved_pairs(args.puzzles)
    removed = collection.read_removed(args.removed)
    rows, seen = [], set()
    for answer, clue, where in pairs:
        if (answer, clue) not in seen and (answer, clue) not in removed:
            seen.add((answer, clue))
            rows.append({'answer': answer, 'clue': clue, 'source': 'puzzle', 'where': where})
    # Rows from other sources (wikipedia, ...) are not rebuilt from puzzles: keep them
    kept = [r for r in collection.read(args.out) if r['source'] != 'puzzle']
    rows += [r for r in kept if (r['answer'], r['clue']) not in seen]
    collection.write(collection.sorted_rows(rows), args.out)

    answers = collections.Counter(r['answer'] for r in rows)
    by_len = collections.Counter(len(a) for a in answers)
    if kept:
        print(f'kept {len(kept)} rows from other sources: '
              + ', '.join(f'{s} {n}' for s, n in collections.Counter(r['source'] for r in kept).items()))
    print(f'{len(pairs)} solved words → {len(rows)} answer/clue pairs, {len(answers)} distinct answers '
          f'({sum(1 for n in answers.values() if n > 1)} with more than one clue)')
    print('answers by length: ' + ' · '.join(f'{n}: {by_len[n]}' for n in sorted(by_len)))
    print(f'written to {args.out}')


if __name__ == '__main__':
    main()
