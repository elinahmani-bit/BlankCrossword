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

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the repository (helper/generator/ is two levels down)
CANDIDATES = os.path.join(ROOT, 'data', 'wikidata-candidates.tsv')
REJECTED = os.path.join(ROOT, 'data', 'wikidata-rejected.tsv')
FIELDS = ['word', 'answer', 'category', 'description', 'sitelinks', 'freq', 'qid', 'article', 'israel']

_lock = threading.Lock()


ISRAEL_BONUS = 2


def fame(sitelinks, freq, israel=False):
    """One number to sort by: how widely known the item is in the world
    (log2 of sitelinks), plus up to 1 when Hebrew speakers use the word. The
    bonus is small: many place names are also common words (איפה, אדם), and
    their frequency says nothing about the place. A place in Israel gets
    ISRAEL_BONUS: a Hebrew solver knows הר כחל, though few languages do."""
    return round(math.log2(1 + sitelinks) + min(1.0, 0.25 * math.log2(1 + freq / 100))
                 + (ISRAEL_BONUS if israel else 0), 2)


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
        r['israel'] = r.get('israel') == '1'
    return rows


def write_candidates(rows, path=None):
    path = path or CANDIDATES
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, FIELDS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows({**r, 'israel': '1' if r.get('israel') in (True, '1') else ''} for r in rows)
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
    """Every item, best known first: [{word, answer, category, description,
    sitelinks, freq, qid, article, fame, status, pairs}].
    status: 'added' - a Wikidata pair was accepted for this item (the name
    it records, see where_for, is the item's), or the collection already has
    the word with the item's very description as its clue; 'rejected'; or
    'open'. pairs: the collection's pairs for the item's answer or name, from
    any source - another meaning of the word (קוק, ההר) leaves the item open,
    shown with them - [{answer, clue, source, own}], own: accepted for this
    item, matched by its name and category (קניה the country, not the city),
    or by name alone when only one item has it. Blocklisted words are left
    out."""
    blocked = set(blocklists.read_all())
    by_grid = {}    # the collection's pairs by the grid form of their answer
    named = {}      # Wikidata pairs by (the grid form of the item's name, category)
    for r in collection_rows:
        pair = {'answer': r['answer'], 'clue': r['clue'], 'source': r['source']}
        grid = collection.grid_form(r['answer'])
        by_grid.setdefault(grid, []).append(pair)
        if r['source'] == 'wikidata':
            category, original = parse_where(r['where'])
            name = collection.grid_form(original) if original else grid
            named.setdefault((name, category), []).append(pair)
            named.setdefault((name, None), []).append(pair)
            if name != grid:
                by_grid.setdefault(name, []).append(pair)
    rejected = read_rejected(rejected_path)
    items = read_candidates(candidates_path)
    names = {}
    for r in items:
        g = collection.grid_form(r['word'])
        names[g] = names.get(g, 0) + 1
    out = []
    for r in items:
        grid, word_grid = collection.grid_form(r['answer']), collection.grid_form(r['word'])
        if grid in blocked or word_grid in blocked or not 2 <= len(grid) <= 12:
            continue
        own = named.get((word_grid, r['category'])) or (named.get((word_grid, None), []) if names[word_grid] == 1 else [])
        found = by_grid.get(grid, []) + (by_grid.get(word_grid, []) if word_grid != grid else [])
        found = [p for i, p in enumerate(found) if p not in found[:i]]
        same_clue = any(' '.join(p['clue'].split()) == ' '.join(r['description'].split()) for p in found)
        status = 'added' if own or same_clue else 'rejected' if word_grid in rejected else 'open'
        out.append({**r, 'fame': fame(r['sitelinks'], r['freq'], r['israel']), 'status': status,
                    'pairs': [{**p, 'own': any(p is o for o in own)} for p in found]})
    rank_generic_first(out)
    out.sort(key=lambda r: -r['fame'])
    return out


# People and places whose name starts another's are different things
# (מיכלאנג'לו, באר → באר שבע): no generic ranking for them
NOT_GENERIC = {'מדינות', 'ערים', 'נהרות', 'הרים', 'איים', 'סופרים', 'משוררים', 'מלחינים', 'ציירים', 'מדענים'}


def rank_generic_first(items):
    """A generic item before its variants: when an item's name starts
    another's in the same category (חסידה → חסידה לבנה, דבורת הדבש →
    דבורת הדבש המערבית), its fame rises just above the best-known
    variant's. Sets 'variants' (how many) on the generic ones."""
    by_name = {(r['category'], r['word']): r for r in items}
    best = {}
    for r in items:
        if r['category'] in NOT_GENERIC:
            continue
        words = r['word'].split()
        for n in range(1, len(words)):
            generic = by_name.get((r['category'], ' '.join(words[:n])))
            if generic:
                g = id(generic)
                count, top = best.get(g, (0, 0))
                best[g] = (count + 1, max(top, r['fame']))
    for r in items:
        count, top = best.get(id(r), (0, 0))
        r['variants'] = count
        if count and r['fame'] <= top:
            r['fame'] = round(top + 0.01, 2)


def accept(word, clue, category, answer=None, path=None):
    """Add the item to the collection (source 'wikidata'), as `answer` if
    given (נחל שורק as שורק, for the clue "נחל בישראל"). Returns the new row."""
    answer = answer or word
    if ',' in answer:
        raise collection.EditError('תשובה אחת בלבד')
    added, _ = collection.add_many(answer, clue, path, source='wikidata', where=where_for(category, word, answer))
    return added[0]
