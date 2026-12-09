#!/usr/bin/env python3
"""Build the generator's Hebrew word list: data/words.txt.

Sources (all local; data/ is git-ignored because Hspell is GPL):
  - Hspell's dictionary (/usr/share/hspell/hebrew.wgz): every inflected form,
    without prefixes (ו/ה/ב/ל/מ/ש/כ). Install with `sudo apt install hspell`.
  - A word-frequency list (data/he_freq_50k.txt, "word count" per line), from
    https://github.com/hermitdave/FrequencyWords (OpenSubtitles 2018, CC-BY-SA 4.0).
  - Answers from solved puzzles in the crosswords folder (default ~/Insync/Crosswords).
Words in tools/blocked-words (vulgar or offensive forms) and tools/unwanted-words
(valid forms that don't belong in a puzzle: odd, archaic, non-standard) are left out.

Output, one word per line, sorted by score (highest first):
  word<TAB>score<TAB>sources
  - word: Hebrew letters only, final letters written as regular letters, 2-12 letters.
  - score: 0-100. 10*log10(frequency count); 0 when the word isn't in the frequency
    list; known answers get at least KNOWN_SCORE (the bottom of the common tier,
    so a new puzzle doesn't lean on answers that were already solved).
  - sources: h = Hspell, k = a known answer from a solved puzzle.
Words with score > 0 form the "common" tier; all words form the "full" tier.

Also writes data/known-clues.tsv (answer<TAB>clue), the real clues of the known
answers, for use as style examples when generating clues.
"""

import argparse
import glob
import gzip
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HSPELL = '/usr/share/hspell/hebrew.wgz'
FINALS = str.maketrans('םןץףך', 'מנצפכ')
HEBREW_WORD = re.compile(r'^[א-ת]+$')
MIN_LEN, MAX_LEN = 2, 12
sys.path.insert(0, ROOT)
from generator import blocklists  # noqa: E402
KNOWN_SCORE = 21  # the lowest score in the frequency list: kept in the common tier, but not preferred


def normalize(word):
    """Return the word with regular letters instead of finals, or None if it isn't a plain Hebrew word."""
    word = word.strip().translate(FINALS)
    if not HEBREW_WORD.match(word) or not MIN_LEN <= len(word) <= MAX_LEN:
        return None
    return word


def hspell_words(path):
    """Decode Hspell's wzip format: letters are appended to the current word; a
    number ends a word and says how many letters to remove before the next one."""
    data = gzip.open(path).read().decode('iso-8859-8')
    words, current, remove = [], '', None
    for ch in data:
        if ch.isdigit():
            if remove is None:
                words.append(current)
                remove = 0
            remove = remove * 10 + int(ch)
        else:
            if remove:
                current = current[:-remove]
            remove = None
            current += ch
    if remove is None and current:
        words.append(current)
    return words


def frequencies(path):
    counts = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            parts = line.split()
            if len(parts) != 2 or not parts[1].isdigit():
                continue
            word = normalize(parts[0])
            if word:
                counts[word] = counts.get(word, 0) + int(parts[1])
    return counts


def known_answers(folder):
    """(answer, clue) pairs from saved puzzles; answers are already in regular letters."""
    pairs = []
    for path in sorted(glob.glob(os.path.join(folder, '*.json'))):
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError) as err:
            print(f'skipping {path}: {err}', file=sys.stderr)
            continue
        for kind in ('horizontal', 'vertical'):
            for entry in data.get(kind, []):
                for word in entry.get('words', []):
                    answer = normalize(word.get('answer', ''))
                    clue = ' '.join(word.get('clue', '').split())
                    if answer and clue:
                        pairs.append((answer, clue))
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--hspell', default=HSPELL)
    parser.add_argument('--freq', default=os.path.join(ROOT, 'data', 'he_freq_50k.txt'))
    parser.add_argument('--puzzles', default=os.path.expanduser('~/Insync/Crosswords'))
    parser.add_argument('--blocklist', action='append', help='a list of words to leave out '
                        '(repeatable; default: tools/blocked-words and tools/unwanted-words)')
    parser.add_argument('--out', default=os.path.join(ROOT, 'data'))
    args = parser.parse_args()

    if not os.path.exists(args.hspell):
        sys.exit(f'{args.hspell} not found — install Hspell: sudo apt install hspell')
    if not os.path.exists(args.freq):
        sys.exit(f'{args.freq} not found — download it:\n  curl -sSfL -o {args.freq} '
                 'https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/he/he_50k.txt')

    raw = hspell_words(args.hspell)
    sources = {}
    for w in raw:
        word = normalize(w)
        if word:
            sources.setdefault(word, set()).add('h')
    known = known_answers(args.puzzles)
    for answer, _ in known:
        sources.setdefault(answer, set()).add('k')

    blocked = set()
    counts_by_list = []
    for path in args.blocklist or blocklists.paths():
        words, problems = blocklists.read(path)
        for number, text in problems:
            print(f'{os.path.basename(path)}:{number}: not a word, ignored: {text!r}', file=sys.stderr)
        counts_by_list.append(f'{os.path.basename(path)} {len(words)}')
        blocked |= words
    for word in blocked:
        sources.pop(word, None)

    counts = frequencies(args.freq)
    rows = []
    for word, src in sources.items():
        count = counts.get(word, 0)
        score = min(100, round(10 * math.log10(count))) if count > 1 else 0
        if 'k' in src:
            score = max(score, KNOWN_SCORE)
        rows.append((word, score, ''.join(sorted(src))))
    rows.sort(key=lambda r: (-r[1], len(r[0]), r[0]))

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, 'words.txt'), 'w', encoding='utf-8') as f:
        for word, score, src in rows:
            f.write(f'{word}\t{score}\t{src}\n')
    seen = set()
    with open(os.path.join(args.out, 'known-clues.tsv'), 'w', encoding='utf-8') as f:
        for answer, clue in known:
            if (answer, clue) not in seen:
                seen.add((answer, clue))
                f.write(f'{answer}\t{clue}\n')

    common = [r for r in rows if r[1] > 0]
    print(f'Hspell forms: {len(raw)}; known answers: {len({a for a, _ in known})}; left out: {", ".join(counts_by_list)}')
    print(f'words.txt: {len(rows)} words, {len(common)} common (score > 0)')
    by_len = {}
    for word, score, _ in rows:
        n = len(word)
        all_n, common_n = by_len.get(n, (0, 0))
        by_len[n] = (all_n + 1, common_n + (score > 0))
    print('length: all / common')
    for n in sorted(by_len):
        print(f'  {n:2}: {by_len[n][0]:7} / {by_len[n][1]:6}')


if __name__ == '__main__':
    main()
