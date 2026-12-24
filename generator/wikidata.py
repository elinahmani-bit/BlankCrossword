"""Wikidata candidates: items to hand-pick into the collection.

tools/wikidata-download.py fetches, per category (ערים, הרים, סופרים...), the
items that have a Hebrew Wikipedia article, with their Hebrew label and
Wikidata's Hebrew description, which is already clue-like ("בירת אלבניה",
"סופר רוסי"). Many items are obscure, so each gets a fame score:
    - sitelinks: in how many language editions of Wikipedia the item has an
      article (Tirana ~200, a small town ~20)
    - freq: how often the answer appears in Hebrew subtitles (he_freq_50k.txt)
Files (git-ignored, under data/):
    wikidata-candidates.tsv  word (the Wikidata name), answer (as offered: a
                             person's surname), category, description,
                             sitelinks, freq, qid, Hebrew article URL
    wikidata-rejected.tsv    word, category, date: ✖ in the candidates page,
                             or a wikidata pair deleted in the editor
The candidates page (candidates.html, through the helper) lists the items not
yet in the collection nor rejected, by category, best known first. ✔ adds the
pair with source 'wikidata'.
"""

import csv
import datetime
import math
import os
import threading

from . import blocklists
from . import collection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CANDIDATES = os.path.join(ROOT, 'data', 'wikidata-candidates.tsv')
REJECTED = os.path.join(ROOT, 'data', 'wikidata-rejected.tsv')
FIELDS = ['word', 'answer', 'category', 'description', 'sitelinks', 'freq', 'qid', 'article']

_lock = threading.Lock()


def fame(sitelinks, freq):
    """One number to sort by: how widely known the item is in the world
    (log2 of sitelinks), plus up to 1 when Hebrew speakers use the word. The
    bonus is small: many place names are also common words (איפה, אדם), and
    their frequency says nothing about the place."""
    return round(math.log2(1 + sitelinks) + min(1.0, 0.25 * math.log2(1 + freq / 100)), 2)


def read_candidates(path=None):
    path = path or CANDIDATES
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    for r in rows:
        r['sitelinks'] = int(r['sitelinks'] or 0)
        r['freq'] = int(r['freq'] or 0)
        r['answer'] = r.get('answer') or r['word']
        r.setdefault('qid', '')
        r.setdefault('article', '')
    return rows


def write_candidates(rows, path=None):
    path = path or CANDIDATES
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def read_rejected(path=None):
    """{grid form: category}"""
    path = path or REJECTED
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8', newline='') as f:
        return {collection.grid_form(r[0]): (r[1] if len(r) > 1 else '')
                for r in csv.reader(f, delimiter='\t') if r and r[0] != 'word'}


def reject(word, category='', path=None):
    path = path or REJECTED
    with _lock:
        new = not os.path.exists(path)
        with open(path, 'a', encoding='utf-8', newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            if new:
                w.writerow(['word', 'category', 'date'])
            w.writerow([word, category, datetime.date.today().isoformat()])


def unreject(word, path=None):
    path = path or REJECTED
    grid = collection.grid_form(word)
    with _lock:
        if not os.path.exists(path):
            return
        with open(path, encoding='utf-8', newline='') as f:
            rows = list(csv.reader(f, delimiter='\t'))
        keep = [r for r in rows if r and (r[0] == 'word' or collection.grid_form(r[0]) != grid)]
        with open(path + '.tmp', 'w', encoding='utf-8', newline='') as f:
            csv.writer(f, delimiter='\t', lineterminator='\n').writerows(keep)
        os.replace(path + '.tmp', path)


WHERE_PREFIX = 'ויקינתונים:'


def where_for(category, original, answer):
    """The collection's 'where' for a picked item: its category, and its
    Wikidata name when the answer was changed ("ויקינתונים: נהרות · נחל שורק")."""
    where = f'{WHERE_PREFIX} {category}'.strip()
    if collection.grid_form(original) != collection.grid_form(answer):
        where += f' · {original}'
    return where


def parse_where(where):
    """(category, the Wikidata name or None) from where_for's text."""
    rest = where.replace(WHERE_PREFIX, '', 1).strip()
    category, _, original = rest.partition(' · ')
    return category.strip(), original.strip() or None


def candidates(collection_rows, candidates_path=None, rejected_path=None):
    """The items still to decide on, and the rejected ones:
    [{word, category, description, sitelinks, freq, fame, rejected}],
    best known first. Items whose answer is in the collection or on the
    blocklists are left out."""
    have = {collection.grid_form(r['answer']) for r in collection_rows} | set(blocklists.read_all())
    # Items picked under another answer (נחל שורק → שורק) are named in 'where'
    have |= {collection.grid_form(parse_where(r['where'])[1] or '') for r in collection_rows
             if r['source'] == 'wikidata'} - {''}
    rejected = read_rejected(rejected_path)
    out = []
    for r in read_candidates(candidates_path):
        grid = collection.grid_form(r['answer'])
        if grid in have or collection.grid_form(r['word']) in have or not 2 <= len(grid) <= 12:
            continue
        out.append({**r, 'fame': fame(r['sitelinks'], r['freq']), 'rejected': collection.grid_form(r['word']) in rejected})
    out.sort(key=lambda r: -r['fame'])
    return out


def accept(word, clue, category, answer=None, path=None):
    """Add the item to the collection (source 'wikidata'), as `answer` if
    given (נחל שורק as שורק, for the clue "נחל בישראל"). Returns the new row."""
    answer = answer or word
    if ',' in answer:
        raise collection.EditError('תשובה אחת בלבד')
    added, _ = collection.add_many(answer, clue, path, source='wikidata', where=where_for(category, word, answer))
    return added[0]
