#!/usr/bin/env python3
"""Add the next most common Wikipedia entries to the collection, with clues by Claude.

    python3 tools/add-wikipedia.py [--count 200] [--category "מושגים ושמות עצם"] [--dry-run]

Picks the most common single words (3-7 letters) of the category that were
never picked before, asks Claude (one call per 50) to shorten each Wikipedia
definition into a crossword clue or reject the entry, then appends accepted
entries to data/collection.tsv (source 'wikipedia') and rejected ones to
data/wikipedia-skipped.tsv. See generator/wikipedia.py. Costs about $0.01 per
entry (Claude Code login on this machine).
"""

import argparse
import collections
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generator import claude_cli  # noqa: E402
from generator import collection  # noqa: E402
from generator import wikipedia as W  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--count', type=int, default=200)
    parser.add_argument('--category', default=W.CATEGORY)
    parser.add_argument('--batch', type=int, default=50)
    parser.add_argument('--model', default=claude_cli.MODEL)
    parser.add_argument('--dry-run', action='store_true', help='show the selection only; no Claude calls, nothing written')
    args = parser.parse_args()

    for path, how in ((W.SOURCE, 'run the scripts in Wikipedia/'), (W.FREQ, 'the subtitle frequency list'),
                      (collection.PATH, 'run tools/build-collection.py')):
        if not os.path.exists(path):
            sys.exit(f'{path} not found ({how})')
    rows = collection.read()
    source = W.read_source()
    category, names = W.resolve_category(source, args.category)
    if not category:
        sys.exit(f'no category "{args.category}"; the categories are: ' + ' · '.join(f'"{n}"' for n in names))
    args.category = category
    entries = W.select(source, args.count, W.read_freq(), W.excluded(rows), category)
    by_len = collections.Counter(len(e['answer']) for e in entries)
    print(f'selected {len(entries)} entries from "{args.category}" '
          f'(by length: {" · ".join(f"{n}: {by_len[n]}" for n in sorted(by_len))})')
    if args.dry_run:
        for e in entries:
            print(f'  {e["title"]:10} {e["definition"][:90]}')
        return
    if not entries:
        return

    def run(system, user, schema):
        return claude_cli.run_claude(system, user, schema, model=args.model, timeout=600)

    accepted, rejected, cost = W.shorten(entries, run, W.examples_from(rows, rng=random.Random()), args.batch)
    # The answer as written is the article's title (e['answer'] is its grid form)
    new_rows = [{'answer': e['title'], 'clue': clue, 'source': 'wikipedia', 'where': e['title']}
                for e, clue in accepted]
    collection.write(collection.sorted_rows(rows + new_rows))
    W.append_skipped([(e['answer'], reason, e['title']) for e, reason in rejected])

    print(f'\nadded {len(accepted)} to {collection.PATH}, skipped {len(rejected)} '
          f'(listed in {W.SKIPPED}); cost ${cost:.2f}')
    for e, clue in accepted:
        print(f'  + {e["title"]:10} {clue}')
    for e, reason in rejected:
        print(f'  - {e["title"]:10} ({reason})')


if __name__ == '__main__':
    main()
