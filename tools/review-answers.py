#!/usr/bin/env python3
"""List collection answers that are probably written differently (a space,
geresh, or a regular פ at the end), for review in the editor (📚).

    python3 tools/review-answers.py                  # write data/answer-suggestions.tsv
    python3 tools/review-answers.py --build-titles   # first rebuild data/written-titles.tsv
                                                     # from the Wikipedia dump (a few minutes)

See generator/review.py for the kinds of suggestions.
"""

import argparse
import collections
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))   # the generator package

from generator import collection, review, wikipedia  # noqa: E402


def dump_titles(dump):
    """The article titles in the Wikipedia dump (namespace pages left out)."""
    proc = subprocess.Popen(['bzcat', dump], stdout=subprocess.PIPE, text=True, encoding='utf-8')
    for line in proc.stdout:
        line = line.strip()
        if line.startswith('<title>') and line.endswith('</title>'):
            title = line[7:-8]
            if ':' not in title:
                yield title
    proc.wait()


def count_phrases(phrases, dump):
    """{phrase: times it appears in the dump's text, as whole words}."""
    import tempfile
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', suffix='.txt') as patterns:
        patterns.write(''.join(f'{p}\n' for p in phrases))
        patterns.flush()
        out = subprocess.run(f'bzcat "{dump}" | grep -F -o -w -f "{patterns.name}"', shell=True,
                             capture_output=True, text=True, encoding='utf-8',
                             env={**os.environ, 'LC_ALL': 'C.UTF-8'}).stdout
    counts = collections.Counter(out.split('\n'))
    return {p: counts.get(p, 0) for p in phrases}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--build-titles', action='store_true', help='rebuild the written titles first')
    parser.add_argument('--hewiki-titles', help='a file of Wikipedia titles, one per line (instead of reading the dump)')
    args = parser.parse_args()

    if args.build_titles or not os.path.exists(review.TITLES) or not os.path.exists(review.PLAIN_TITLES):
        if args.hewiki_titles:
            with open(args.hewiki_titles, encoding='utf-8') as f:
                counts = review.build_titles(line.rstrip('\n') for line in f)
        else:
            print(f'reading titles from {review.HEWIKI_DUMP} (a few minutes)...')
            counts = review.build_titles(dump_titles(review.HEWIKI_DUMP))
        print(f'{counts[0]} titles written with a space or geresh in {review.TITLES}, '
              f'{counts[1]} one-word titles in {review.PLAIN_TITLES}')

    rows = collection.read()
    freq, titles, plain, dismissed = (wikipedia.read_freq(), review.read_titles(), review.read_plain_titles(),
                                      review.read_dismissed())
    # Two-word candidates are kept only if Wikipedia's text has the phrase:
    # count the new ones in the dump (a couple of minutes), and keep the counts
    counts = review.read_split_counts()
    new = sorted({i['suggestion'] for i in review.suggest(rows, freq, titles, plain, dismissed)
                  if i['reason'] == 'split'} - set(counts))
    if new and os.path.exists(review.HEWIKI_DUMP):
        print(f'counting {len(new)} two-word phrases in {review.HEWIKI_DUMP} (a couple of minutes)...')
        counts.update(count_phrases(new, review.HEWIKI_DUMP))
        review.write_split_counts(counts)
    items = review.suggest(rows, freq, titles, plain, dismissed, split_counts=counts)
    review.write_suggestions(items)
    by_reason = collections.Counter(item['reason'] for item in items)
    print(f'{len(items)} suggestions in {review.SUGGESTIONS} ('
          + ', '.join(f'{review.REASONS[r]}: {n}' for r, n in by_reason.most_common()) + ')')
    for reason in review.REASONS:
        sample = [f"{i['answer']} → {i['suggestion']}" for i in items if i['reason'] == reason][:12]
        if sample:
            print(f'  {review.REASONS[reason]}: ' + ' · '.join(sample))
    print(f'result: suggestions {len(items)}')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nstopped; the suggestions file is unchanged', flush=True)
        print('result: stopped', flush=True)
        sys.exit(130)
