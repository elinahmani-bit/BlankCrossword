#!/usr/bin/env python3
"""Ask Claude to check Wikipedia clues in the collection against their definitions.

    python3 tools/check-wikipedia-clues.py [--all] [--batch 50] [--model opus]

By default checks the one-word clues (the riskiest: a "synonym" can be wrong,
like קלויסטר for מנזר). --all checks every Wikipedia clue. Nothing in the
collection changes: the suspects are written to data/clue-check.tsv
(answer, clue, problem, suggestion) to fix in the 📚 editor. Costs about
$0.002 per clue (Claude Code login on this machine).
"""

import argparse
import csv
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))   # the generator package
from generator import claude_cli  # noqa: E402
from generator import collection  # noqa: E402
from generator import wikipedia as W  # noqa: E402

OUT = os.path.join(ROOT, 'data', 'clue-check.tsv')

SYSTEM_PROMPT = """You check clues of a Hebrew crossword (the style of the Israeli newspaper Israel Hayom).

For each numbered entry you get an answer, its clue, and the answer's Wikipedia definition.
First write clue_meaning: what the clue means to a Hebrew reader on its own, as a Hebrew dictionary would define it, without looking at the answer. Then compare that meaning with the answer's definition: would a solver who reads the clue arrive at this answer?
Mark ok=false for:
- wrong: the clue means something else in Hebrew (for example a loanword whose meaning is taken from English: קלויסטר is a cloister walkway, not a monastery, so it is wrong for מנזר);
- narrow: the clue is only a part, a kind or an example of the answer (רעמה, בלורית for שיער);
- vague: the clue fits many common answers equally well;
- rare sense: the clue is about an obscure sense while the word has a familiar one.
Short clues, kinds marked by "מין" (מין עץ), and the newspaper's usual terseness are fine. When ok=false, give the problem in a few Hebrew words and a better clue (1-4 Hebrew words, no slashes, not containing the answer). When ok=true leave problem and suggestion empty. Answer every entry."""

SCHEMA = {
    'type': 'object',
    'properties': {
        'items': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'id': {'type': 'integer'},
                    'clue_meaning': {'type': 'string'},
                    'ok': {'type': 'boolean'},
                    'problem': {'type': 'string'},
                    'suggestion': {'type': 'string'},
                },
                'required': ['id', 'clue_meaning', 'ok', 'problem', 'suggestion'],
            },
        },
    },
    'required': ['items'],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--all', action='store_true', help='check every Wikipedia clue, not only one-word ones')
    parser.add_argument('--batch', type=int, default=50)
    parser.add_argument('--model', default=claude_cli.MODEL)
    args = parser.parse_args()

    definitions = {r['Word']: r['Definition'] for r in W.read_source()}
    rows = [r for r in collection.read() if r['source'] == 'wikipedia'
            and (args.all or ' ' not in r['clue'].strip())]
    entries = [(r, definitions.get(r['where'], '')) for r in rows]
    print(f'checking {len(entries)} clues')

    suspects, total = [], 0.0
    for start in range(0, len(entries), args.batch):
        part = entries[start:start + args.batch]
        user = 'Entries (id. answer — clue — Wikipedia definition):\n' + '\n'.join(
            f'{i}. {r["answer"]} — {r["clue"]} — {d}' for i, (r, d) in enumerate(part))
        data, cost = claude_cli.run_claude(SYSTEM_PROMPT, user, SCHEMA, model=args.model, timeout=600)
        total += cost or 0
        replies = {it['id']: it for it in data.get('items', []) if isinstance(it.get('id'), int)}
        for i, (r, _) in enumerate(part):
            it = replies.get(i)
            if it and not it.get('ok'):
                suspects.append((r['answer'], r['clue'], W.clean(it.get('problem', '')), W.clean(it.get('suggestion', ''))))
        print(f'  batch {start // args.batch + 1}: {len(part)} clues, ${cost or 0:.2f}')

    with open(OUT, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow(['answer', 'clue', 'problem', 'suggestion'])
        w.writerows(suspects)
    print(f'{len(suspects)} suspects of {len(entries)} → {os.path.relpath(OUT, ROOT)} (${total:.2f})')
    for a, c, p, s in suspects:
        print(f'  {a:10} {c:22} {p:28} → {s}')


if __name__ == '__main__':
    main()
