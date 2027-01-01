#!/usr/bin/env python3
"""Write prepared hints (💡) for the collection's pairs, with Claude.

    python3 tools/write-hints.py [--count 500] [--random] [--redo] [--dry-run]

Each pair without hints gets a nudge and a stronger hint, 50 pairs per
Claude call, saved to data/hints.tsv after each call (so it can be stopped
and run again). The prompt is docs/prompts/hints.md. A hint that contains the
answer is dropped, and its pair is tried again on the next run.
--redo writes again pairs that already have hints (to try an edited prompt);
--random picks the pairs at random (for a sample) instead of in order.
"""

import argparse
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))   # the generator package
from generator import claude_cli  # noqa: E402
from generator import collection  # noqa: E402
from generator import hints as H  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--count', type=int, default=0, help='at most this many pairs (default: all)')
    parser.add_argument('--random', action='store_true', help='pick the pairs at random')
    parser.add_argument('--redo', action='store_true', help='also pairs that already have hints')
    parser.add_argument('--batch', type=int, default=50)
    parser.add_argument('--model', default='sonnet', help='Claude model alias or full name (default: sonnet, the latest Sonnet)')
    parser.add_argument('--dry-run', action='store_true', help='show the selection only; no Claude calls')
    args = parser.parse_args()

    rows = collection.read()
    index = H.read()
    todo = H.pending(rows, {} if args.redo else index)
    print(f'{len(rows)} pairs, {len(index)} with hints, {len(todo)} to write')
    if args.random:
        random.shuffle(todo)
    if args.count:
        todo = todo[:args.count]
    if args.dry_run:
        for r in todo[:30]:
            print(f'  {r["answer"]} — {r["clue"]}')
        return
    if not todo:
        print('result: written 0, failed 0, cost $0.00')
        return

    def run(system, user, schema):
        return claude_cli.run_claude(system, user, schema, model=args.model, timeout=600)

    try:
        written, failed, cost = H.write_hints(todo, run, args.batch)
    except KeyboardInterrupt:
        print('\nstopped; what was written so far is saved', flush=True)
        print('result: stopped', flush=True)
        sys.exit(130)
    print(f'\nwrote {len(written)} to {H.PATH}; {len(failed)} failed (tried again next run); cost ${cost:.2f}')
    print(f'result: written {len(written)}, failed {len(failed)}, cost ${cost:.2f}')
    for r, nudge, hint in written[:40]:
        print(f'  {r["answer"]} — {r["clue"]}\n      💡 {nudge}\n      💡💡 {hint}')
    for r, why in failed:
        print(f'  ✗ {r["answer"]} — {r["clue"]}: {why}')


if __name__ == '__main__':
    main()
