#!/usr/bin/env python3
"""Import newly solved puzzles into the collection (data/collection.tsv).

    python3 tools/build-collection.py [--puzzles FOLDER] [--include-unfinished]

The collection is the master copy: each puzzle is imported once, and its name
is recorded in data/imported-puzzles, so later runs skip it and edits made in
the editor (📚) are never overwritten. Reads the newspaper puzzles in the
folder (default ~/Insync/Crosswords); generated puzzles (🎲) are skipped. A
puzzle with unsolved words waits until it is finished, unless
--include-unfinished (then only its solved words are imported). A pair that is
already in the collection isn't added twice.

To import a puzzle again (e.g. after fixing it), delete its line from
data/imported-puzzles. See generator/collection.py.
"""

import argparse
import collections
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))   # the generator package
from generator import collection  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--puzzles', default=collection.PUZZLES)
    parser.add_argument('--out', default=collection.PATH)
    parser.add_argument('--imported', default=collection.IMPORTED, help='the list of imported puzzles')
    parser.add_argument('--include-unfinished', action='store_true',
                        help='also import puzzles with unsolved words (their solved words only)')
    args = parser.parse_args()

    imported, waiting = collection.import_puzzles(args.puzzles, args.out, args.imported, args.include_unfinished)
    if imported:
        for name, added in imported:
            print(f'imported {name}: {added} new pairs')
    else:
        print('no new puzzles to import')
    for name, unsolved in waiting:
        print(f'waiting: {name} has {unsolved} unsolved words (finish it, or use --include-unfinished)')

    rows = collection.read(args.out)
    answers = collections.Counter(collection.grid_form(r['answer']) for r in rows)
    sources = collections.Counter(r['source'] for r in rows)
    print(f'collection: {len(answers)} answers, {len(rows)} pairs ('
          + ', '.join(f'{s} {n}' for s, n in sources.most_common()) + ')')
    print(f'result: puzzles {len(imported)}, pairs {sum(n for _, n in imported)}, waiting {len(waiting)}')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nstopped; nothing was imported', flush=True)
        print('result: stopped', flush=True)
        sys.exit(130)
