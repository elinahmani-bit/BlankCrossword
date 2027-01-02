#!/usr/bin/env python3
"""Add the next most common Wikipedia entries to the collection, with clues by Claude.

    python3 tools/add-wikipedia.py [--count 200] [--category "מושגים ושמות עצם"] [--preview] [--dry-run]
    python3 tools/add-wikipedia.py --stats [--max-len 10] [--words 2]

--preview puts the results in data/wikipedia-preview.tsv instead, to review
in 📚 (מצב → 📥 ממתינים מוויקיפדיה): adopt or reject each item there.
--stats prints, per category, how many entries can be picked, how many are
already in the collection, rejected, waiting, and left.

Picks the best known single words (3-7 letters) of the category that were
never picked before (by the article's sitelinks on Wikidata, fetched for all
articles at once from QLever and cached in data/wikipedia-fame.tsv; --rank freq: by the subtitle
frequency list, as before), asks Claude (one call per 50) to shorten each Wikipedia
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
sys.path.insert(0, os.path.join(ROOT, 'helper'))   # the generator package
from generator import claude_cli  # noqa: E402
from generator import collection  # noqa: E402
from generator import wikipedia as W  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--count', type=int, default=200, help='number of entries to add (default 200)')
    parser.add_argument('--category', default=W.CATEGORY, help=f'Wikipedia category (default: {W.CATEGORY})')
    parser.add_argument('--batch', type=int, default=50, help='batch size (default 50)')
    parser.add_argument('--model', default=claude_cli.MODEL)
    parser.add_argument('--dry-run', action='store_true', help='show the selection only; no Claude calls, nothing written')
    parser.add_argument('--preview', action='store_true', help='write to the waiting area (reviewed in 📚), not the collection')
    parser.add_argument('--rank', choices=('fame', 'freq'), default='fame',
                        help='fame: by the article\'s sitelinks on Wikidata (default); freq: only words in the subtitle frequency list')
    parser.add_argument('--min-len', type=int, default=W.MIN_LEN,
                        help=f'shortest answer, in letters (default {W.MIN_LEN}; down to {W.SHORTEST})')
    parser.add_argument('--max-len', type=int, default=W.MAX_LEN, help=f'longest answer, in letters (default {W.MAX_LEN})')
    parser.add_argument('--words', type=int, default=1, help='titles of up to this many words (default 1; "ים המלח" is 2)')
    parser.add_argument('--refresh-fame', action='store_true', help='fetch every article\'s fame again (QLever, ~2 minutes)')
    parser.add_argument('--stats', action='store_true', help='per category: eligible, collected, rejected, waiting, left')
    args = parser.parse_args()
    if not W.SHORTEST <= args.min_len <= args.max_len:
        parser.error(f'--min-len must be at least {W.SHORTEST} and at most --max-len')

    for path, how in ((W.SOURCE, 'run the scripts in Wikipedia/'), (W.FREQ, 'the subtitle frequency list'),
                      (collection.PATH, 'run tools/build-collection.py')):
        if not os.path.exists(path):
            sys.exit(f'{path} not found ({how})')
    rows = collection.read()
    source = W.read_source()
    if args.stats:
        print(f'{"eligible":>9} {"collected":>9} {"rejected":>9} {"waiting":>8} {"left":>6}   category (entries)')
        for c in W.stats(source, rows, W.read_freq(), max_len=args.max_len, words=args.words, min_len=args.min_len):
            print(f'{c["eligible"]:9} {c["collected"]:9} {c["rejected"]:9} {c["waiting"]:8} {c["left"]:6}   {c["category"]} ({c["entries"]})')
        print(f'eligible: up to {args.words} word(s), {max(W.SHORTEST, args.min_len)}-{args.max_len} letters, a real definition · '
              'collected: in the collection from any source')
        return
    category, names = W.resolve_category(source, args.category)
    if not category:
        sys.exit(f'no category "{args.category}"; the categories are: ' + ' · '.join(f'"{n}"' for n in names))
    args.category = category
    exclude = W.excluded(rows)
    fame = None
    if args.rank == 'fame':
        # Look up the fame of the category's entries not looked up before (free, cached in data/wikipedia-fame.tsv)
        titles = [e['title'] for e in W.candidates(source, exclude, category, args.max_len, args.words, args.min_len).values()]
        fame = W.fetch_fame(titles, refresh=args.refresh_fame)
    entries = W.select(source, args.count, W.read_freq(), exclude, category, args.rank, fame, args.max_len, args.words,
                       args.min_len)
    by_len = collections.Counter(len(e['answer']) for e in entries)
    print(f'selected {len(entries)} entries from "{args.category}" by {args.rank} '
          f'(by length: {" · ".join(f"{n}: {by_len[n]}" for n in sorted(by_len))})')
    if args.dry_run:
        for e in entries:
            score = W.fame_score(e, fame) if fame is not None else None
            print(f'  {e["title"]:10} {"" if score is None else f"{score:4.1f}  "}{e["definition"][:80]}')
        return
    if not entries:
        return

    def run(system, user, schema):
        return claude_cli.run_claude(system, user, schema, model=args.model, timeout=600)

    examples = W.examples_from(rows, rng=random.Random())
    if args.preview:
        # Saved after each batch, so a stopped run (Ctrl+C, or ⏹ in 📚) keeps what was done
        done = {'accepted': 0, 'rejected': 0, 'cost': 0.0}

        def save(acc, rej):
            W.add_preview(acc, rej, args.category)
            done['accepted'] += len(acc)
            done['rejected'] += len(rej)

        try:
            _, _, cost = W.shorten(entries, run, examples, args.batch, category=args.category, on_batch=save)
        except KeyboardInterrupt:
            print(f'\nstopped; {done["accepted"] + done["rejected"]} entries saved to {W.PREVIEW}', flush=True)
            print(f'result: suggested {done["accepted"]}, rejected {done["rejected"]}, stopped', flush=True)
            sys.exit(130)
        print(f'\n{done["accepted"]} suggested and {done["rejected"]} rejected by Claude, waiting in {W.PREVIEW}; cost ${cost:.2f}')
        print('review them in 📚: מצב → 📥 ממתינים מוויקיפדיה')
        print(f'result: suggested {done["accepted"]}, rejected {done["rejected"]}, cost ${cost:.2f}')
        return
    accepted, rejected, cost = W.shorten(entries, run, examples, args.batch, category=args.category)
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
