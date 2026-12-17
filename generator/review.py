"""Suggestions for how a collection answer should be written.

The collection keeps answers as normally written ("קב ונקי", "ג'מייקה"), but
most of them came from puzzle grids, which have no spaces, geresh or final
letters. suggest() finds answers that are probably written differently:

  'title'  a Wikipedia / Wiktionary title with the same letters, written with
           a space, geresh, gershayim or hyphen (גמייקה → ג'מייקה), when the
           answer isn't a common word as it is
  'split'  two common words with the same letters (משכידו → משך ידו), when the
           answer isn't a word itself and the two words appear together in
           Wikipedia's text at least MIN_SPLIT_COUNT times
  'pe'     ends with ף, but the word is usually written with a regular פ at
           the end (loanwords: ג'יפ, פיליפ)

The suggestions are written to data/answer-suggestions.tsv by
tools/review-answers.py; the editor (📚) shows them, and applies or dismisses
each one. A dismissed suggestion is recorded in
data/answer-suggestions-dismissed.tsv and never suggested again.
"""

import csv
import os
import re

from . import collection
from .collection import grid_form, with_final, written_form

ROOT = collection.ROOT
SUGGESTIONS = os.path.join(ROOT, 'data', 'answer-suggestions.tsv')
DISMISSED = os.path.join(ROOT, 'data', 'answer-suggestions-dismissed.tsv')
TITLES = os.path.join(ROOT, 'data', 'written-titles.tsv')
PLAIN_TITLES = os.path.join(ROOT, 'data', 'plain-titles.txt')   # one-word titles: a word as it is
HEWIKI_DUMP = os.path.join(ROOT, 'Wikipedia', 'hewiki-latest-pages-articles.xml.bz2')
WIKTIONARY_TITLES = os.path.join(ROOT, 'Wiktionary', 'hewiktionary-latest-all-titles-in-ns0')
CATEGORIZED = os.path.join(ROOT, 'Wikipedia', 'categories', 'all_categorized.csv')

COMMON = 50          # a word seen this often in the frequency list is a word as it is
SPLIT_MIN = 150      # each part of a split must be at least this common
MIN_SPLIT_COUNT = 5  # ... and the two words must appear together this often in Wikipedia
SPLIT_COUNTS = os.path.join(ROOT, 'data', 'split-counts.tsv')   # phrase<TAB>count, from the dump
SEPARATED = re.compile(r'''[ '"-]''')
REASONS = {'title': 'כך בוויקיפדיה / בוויקימילון', 'split': 'אולי שתי מילים', 'pe': 'אולי פ רגילה בסוף'}


# ----- Written titles: {grid form: [written, ...]} -----

def title_forms(titles):
    """(grid, written) for each Hebrew title of 2-12 letters (a disambiguation
    in parentheses dropped). Abbreviations ending with ' are left out."""
    for title in titles:
        title = re.sub(r'\s*\([^)]*\)\s*$', '', title.replace('_', ' ').strip())
        written = written_form(title)
        if written and not written.endswith("'") and len(grid_form(written)) <= 12:
            yield grid_form(written), written


def build_titles(hewiki_titles, path=TITLES, plain_path=PLAIN_TITLES):
    """Collect the titles of Wiktionary, the categorized Wikipedia entries and
    all Hebrew Wikipedia articles (hewiki_titles: an iterable of titles): those
    written with a space, geresh, gershayim or hyphen into the titles file
    (earlier sources first), one-word titles into the plain titles file."""
    seen, lines, plain = set(), [], set()

    def add(source, titles):
        for grid, written in title_forms(titles):
            if not SEPARATED.search(written):
                plain.add(written)
            elif (grid, written) not in seen:
                seen.add((grid, written))
                lines.append(f'{grid}\t{written}\t{source}\n')

    if os.path.exists(WIKTIONARY_TITLES):
        with open(WIKTIONARY_TITLES, encoding='utf-8') as f:
            add('wiktionary', (line.rstrip('\n') for line in f))
    if os.path.exists(CATEGORIZED):
        with open(CATEGORIZED, encoding='utf-8-sig', newline='') as f:
            add('wikipedia', (row['Word'] for row in csv.DictReader(f)))
    add('wikipedia', hewiki_titles)
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# grid form<TAB>title as written<TAB>source (tools/review-answers.py --build-titles)\n')
        f.writelines(lines)
    with open(plain_path, 'w', encoding='utf-8') as f:
        f.writelines(f'{word}\n' for word in sorted(plain))
    return len(lines), len(plain)


def read_plain_titles(path=PLAIN_TITLES):
    if not os.path.exists(path):
        return set()
    with open(path, encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip()}


def read_titles(path=TITLES):
    titles = {}
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                parts = line.rstrip('\n').split('\t')
                if len(parts) >= 2 and not line.startswith('#'):
                    titles.setdefault(parts[0], []).append(parts[1])
    return titles


# ----- Suggestions -----

def best_split(grid, freq):
    """'קב ונקי' for 'קבונקי': the split into two common words whose rarer part
    is the most common, or None."""
    best, score = None, SPLIT_MIN - 1
    for i in range(2, len(grid) - 1):
        a, b = with_final(grid[:i]), with_final(grid[i:])
        s = min(freq.get(a, 0), freq.get(b, 0))
        if s > score:
            best, score = f'{a} {b}', s
    return best


def suggest(rows, freq, titles, plain=frozenset(), dismissed=frozenset(), split_counts=None):
    """[{'answer', 'suggestion', 'reason'}], one per answer at most. An answer
    that is a common word, or a one-word title (plain), as it is gets no
    'title' or 'split' suggestion; short answers (2-3 letters: mostly
    acronyms in the titles) get none either. split_counts: {phrase: times in
    Wikipedia}; None = every split candidate (to count them)."""
    out, done = [], set()
    for row in rows:
        answer = row['answer']
        if answer in done:
            continue
        done.add(answer)
        grid = grid_form(answer)
        found = None
        word = not SEPARATED.search(answer) and (freq.get(answer, 0) >= COMMON or answer in plain)
        if not SEPARATED.search(answer) and not word and len(grid) >= 4:
            options = [t for t in titles.get(grid, []) if t != answer]
            if options:
                found = (options[0], 'title')
            elif len(grid) >= 5:
                split = best_split(grid, freq)
                if split and (split_counts is None or split_counts.get(split, 0) >= MIN_SPLIT_COUNT):
                    found = (split, 'split')
        if not found and answer.endswith('ף'):
            pe = answer[:-1] + 'פ'
            if answer not in plain and (freq.get(pe, 0) > freq.get(answer, 0) or pe in plain):
                found = (pe, 'pe')
        if found and (answer, found[0]) not in dismissed:
            out.append({'answer': answer, 'suggestion': found[0], 'reason': found[1]})
    return out


def read_split_counts(path=SPLIT_COUNTS):
    counts = {}
    for p in _read_pairs(path):
        if p[1].isdigit():
            counts[p[0]] = int(p[1])
    return counts


def write_split_counts(counts, path=SPLIT_COUNTS):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# two-word phrase<TAB>times in the Wikipedia dump (tools/review-answers.py)\n')
        f.writelines(f'{phrase}\t{n}\n' for phrase, n in sorted(counts.items()))


def write_suggestions(items, path=SUGGESTIONS):
    with open(path, 'w', encoding='utf-8') as f:
        f.write('# answer<TAB>suggested spelling<TAB>reason (tools/review-answers.py; apply or dismiss in 📚)\n')
        for item in items:
            f.write(f"{item['answer']}\t{item['suggestion']}\t{item['reason']}\n")


def _read_pairs(path):
    pairs = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                parts = line.rstrip('\n').split('\t')
                if len(parts) >= 2 and not line.startswith('#'):
                    pairs.append(parts)
    return pairs


def read_dismissed(path=None):
    return {(p[0], p[1]) for p in _read_pairs(path or DISMISSED)}


def dismiss(answer, suggestion, path=None):
    path = path or DISMISSED
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8') as f:
        if new:
            f.write('# Spelling suggestions dismissed in the editor: answer<TAB>suggestion\n')
        f.write(f'{answer}\t{suggestion}\n')


def current(rows, path=None, dismissed_path=None):
    """The suggestions still open: {answer: {'suggestion', 'reason'}} for
    answers still in the collection, not applied and not dismissed."""
    answers = {r['answer'] for r in rows}
    dismissed = read_dismissed(dismissed_path)
    return {p[0]: {'suggestion': p[1], 'reason': REASONS.get(p[2] if len(p) > 2 else '', '')}
            for p in _read_pairs(path or SUGGESTIONS)
            if p[0] in answers and (p[0], p[1]) not in dismissed}
