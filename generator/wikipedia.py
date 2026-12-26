"""Add Wikipedia entries to the collection, with clues shortened by Claude.

Source: Wikipedia/categories/all_categorized.csv (Word, Grid_Format, Length,
Category, Definition), built by the scripts in Wikipedia/. A definition is the
article's first sentence: correct, but long and encyclopedic.

  1. select()   picks the most common new single words of a category (common =
                by the subtitle frequency list, data/he_freq_50k.txt)
  2. shorten()  asks Claude (in batches) to turn each definition into a short
                crossword clue, or to reject the entry (a title, a name, a
                meaning nobody would guess)
  3. the caller appends accepted entries to the collection (source
                'wikipedia', where = the article title) and rejected ones to
                data/wikipedia-skipped.tsv

Memory between runs: a word is never picked again if it is in the collection
(any source), in wikipedia-skipped.tsv, or in tools/blocked-words /
tools/unwanted-words. So each run adds the next most common words.
"""

import csv
import datetime
import os
import random
import re

from . import blocklists
from . import collection

ROOT = collection.ROOT
SOURCE = os.path.join(ROOT, 'Wikipedia', 'categories', 'all_categorized.csv')
FREQ = os.path.join(ROOT, 'data', 'he_freq_50k.txt')
SKIPPED = os.path.join(ROOT, 'data', 'wikipedia-skipped.tsv')
CATEGORY = 'מושגים ושמות עצם'
MIN_LEN, MAX_LEN = 3, 7          # the lengths a grid needs most
MAX_CLUE_LEN = 40
FINALS = str.maketrans('םןץףך', 'מנצפכ')
NIQQUD = re.compile('[֑-ׇ]')
# Definitions that don't define anything, or define a name
STUB = re.compile(r'^קטגוריה:|שם משפחה|שמות משפחה|שם פרטי|שמות פרטיים')
WORD = re.compile(r'^[א-ת]+$')

SYSTEM_PROMPT = """You write clues for a Hebrew crossword in the style of the Israeli newspaper Israel Hayom.

For each numbered entry you get an answer and its Wikipedia definition (the article's first sentence). Turn the definition into a crossword clue:
- Short: 1-4 Hebrew words, at most 30 characters. Match the style of the example clues.
- The clue must lead a solver to exactly this answer. Use the definition's meaning. If the article is about a rare sense but the word has a familiar everyday sense, clue the familiar sense.
- Base the clue on the given definition, not on what the word means in another language. A one-word clue must be a Hebrew word that means the same thing; never a loanword whose meaning you know from English or another language (קלויסטר is a cloister walkway in Hebrew, not a monastery, so it is no clue for מנזר).
- Clue the whole meaning, not a part, a kind or an example of it (not רעמה, בלורית for שיער).
- Never use the answer itself, a word containing it, or a word of the same root.
- No slashes, no niqqud, no quotation of the definition's long phrasing.

Set keep=false (and give a short reason) when the entry is not a good crossword answer:
- the article is about the title of a work (book, story, film, song), a company or brand, or a person, and the word has no common meaning that fits;
- the answer as written only makes sense as such a title (for example it starts with the article ה because it is a title);
- the definition does not actually say what the word means;
- the word is too obscure for a general-audience crossword.
Otherwise keep=true. Answer every entry."""

SCHEMA = {
    'type': 'object',
    'properties': {
        'items': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'id': {'type': 'integer'},
                    'keep': {'type': 'boolean'},
                    'clue': {'type': 'string'},
                    'reason': {'type': 'string'},
                },
                'required': ['id', 'keep', 'clue', 'reason'],
            },
        },
    },
    'required': ['items'],
}


def clean(text):
    return ' '.join(NIQQUD.sub('', text).split())


def read_freq(path=FREQ):
    freq = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                freq[parts[0]] = int(parts[1])
    return freq


def read_skipped(path=SKIPPED):
    if not os.path.exists(path):
        return set()
    with open(path, encoding='utf-8') as f:
        return {line.split('\t', 1)[0] for line in f if line.strip() and not line.startswith('#')}


def append_skipped(entries, path=SKIPPED):
    """entries: (answer, reason, title)."""
    new = not os.path.exists(path)
    today = datetime.date.today().isoformat()
    with open(path, 'a', encoding='utf-8') as f:
        if new:
            f.write('# Wikipedia entries rejected by tools/add-wikipedia.py: answer<TAB>reason<TAB>title<TAB>date\n')
        for answer, reason, title in entries:
            f.write(f'{answer}\t{clean(reason)}\t{title}\t{today}\n')


def category_key(name):
    """A category name to compare: without punctuation, spaces or underscores,
    so "טבע מדע ורפואה" and the file name טבע_מדע_ורפואה find "טבע, מדע ורפואה"."""
    return re.sub(r'[^א-תa-zA-Z0-9]', '', name or '')


def resolve_category(rows, name):
    """The category's name as in the data, or None; and all the names."""
    names = sorted({r.get('Category', '') for r in rows} - {''})
    return next((n for n in names if category_key(n) == category_key(name)), None), names


def select(rows, count, freq, exclude, category=CATEGORY):
    """The `count` most common new entries of the category:
    [{'answer', 'title', 'definition'}]. rows: dicts from all_categorized.csv."""
    best = {}
    for row in rows:
        if category_key(row.get('Category')) != category_key(category):
            continue
        title, answer = row['Word'].strip(), row['Grid_Format'].strip().translate(FINALS)
        definition = clean(row.get('Definition', ''))
        if (not WORD.match(title) or not WORD.match(answer) or not MIN_LEN <= len(answer) <= MAX_LEN
                or answer in exclude or answer in best or not definition or STUB.search(definition)):
            continue
        count_ = freq.get(title, 0)
        if count_ > 0:
            best[answer] = (count_, {'answer': answer, 'title': title, 'definition': definition})
    ranked = sorted(best.values(), key=lambda cf: (-cf[0], cf[1]['answer']))
    return [entry for _, entry in ranked[:count]]


def leaks(answer, clue):
    """The clue gives the answer away: it contains it (as written, any final forms)."""
    return len(answer) >= 3 and answer in clue.translate(FINALS)


def clue_problem(answer, clue):
    if not clue:
        return 'no clue'
    if len(clue) > MAX_CLUE_LEN:
        return 'clue too long'
    if '/' in clue or NIQQUD.search(clue):
        return 'bad characters in clue'
    if leaks(answer, clue):
        return 'clue contains the answer'
    return None


def user_prompt(entries, examples):
    lines = ['Example clues from the newspaper (answer — clue):']
    lines += [f'{e["answer"]} — {e["clue"]}' for e in examples]
    lines += ['', 'Entries (id. answer — Wikipedia definition):']
    lines += [f'{i}. {e["title"]} — {e["definition"]}' for i, e in enumerate(entries)]
    return '\n'.join(lines)


def shorten(entries, run, examples=(), batch=50, log=print):
    """(accepted, rejected, cost): accepted = [(entry, clue)], rejected = [(entry, reason)].
    run(system, user, schema) -> (data, cost) is the Claude call."""
    accepted, rejected, total = [], [], 0.0
    for start in range(0, len(entries), batch):
        part = entries[start:start + batch]
        data, cost = run(SYSTEM_PROMPT, user_prompt(part, examples), SCHEMA)
        total += cost or 0
        replies = {item['id']: item for item in data.get('items', []) if isinstance(item.get('id'), int)}
        for i, entry in enumerate(part):
            item = replies.get(i)
            if item is None:
                log(f'  no reply for {entry["title"]}; it will be offered again next run')
                continue
            clue = clean(item.get('clue', ''))
            if not item.get('keep'):
                rejected.append((entry, item.get('reason') or 'rejected'))
                continue
            problem = clue_problem(entry['answer'], clue)
            if problem:
                rejected.append((entry, f'{problem}: {clue}'))
            else:
                accepted.append((entry, clue))
        log(f'  batch {start // batch + 1}: {len(part)} entries, ${cost or 0:.2f}')
    return accepted, rejected, total


def examples_from(rows, n=40, rng=None):
    puzzle_rows = [r for r in rows if r['source'] == 'puzzle']
    return (rng or random.Random()).sample(puzzle_rows, min(n, len(puzzle_rows)))


def read_source(path=SOURCE):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def excluded(collection_rows, skipped_path=SKIPPED):
    """Answers never to pick: already collected, rejected before, or in the word lists."""
    return ({collection.grid_form(r['answer']) for r in collection_rows} | {a.translate(FINALS) for a in read_skipped(skipped_path)}
            | set(blocklists.read_all()))
