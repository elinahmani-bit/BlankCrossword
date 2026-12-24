#!/usr/bin/env python3
"""Download the Wikidata candidates for the 🧭 page, best known first.

    python3 tools/wikidata-download.py [--only ערים,הרים]

For each category, asks Wikidata's free public query service for the items
that have an article in Hebrew Wikipedia and in at least a few other languages,
with their sitelinks (in how many languages Wikipedia has an article on them),
then their Hebrew label and description. Writes data/wikidata-candidates.tsv
(see generator/wikidata.py); decisions made in 🧭 are kept, since they're
matched by name. Takes about 10 minutes; no AI, no cost.

Why not Wikidata/Wikidata.py: it asked for items that are directly an
"instance of" the category, which misses most of them (Paris is a "capital",
a kind of city) and finds no people at all (a writer is an instance of
"human" whose occupation is writer), and it kept an arbitrary 3,000.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from generator import collection  # noqa: E402
from generator import wikidata as WD  # noqa: E402
from generator import wikipedia as W  # noqa: E402

ENDPOINT = 'https://query.wikidata.org/sparql'
USER_AGENT = 'BlankCrossword/1.0 (Hebrew crossword word list; python-urllib)'

# (name, kind, Wikidata ids, minimum sitelinks)
#   place: an instance of the class or of any kind of it (Paris: capital → city)
#   thing: the item is itself a kind of the class (guitar → instrument), or an instance
#   person: a human whose occupation is one of these
CATEGORIES = [
    ('מדינות', 'place', ['Q6256'], 10),
    ('ערים', 'place', ['Q515'], 20),
    ('נהרות', 'place', ['Q4022'], 10),
    ('הרים', 'place', ['Q8502'], 10),
    ('איים', 'place', ['Q23442'], 10),
    ('יסודות כימיים', 'thing', ['Q11344'], 1),
    ('כלי נגינה', 'thing', ['Q34379'], 5),
    ('מאכלים', 'thing', ['Q2095'], 10),
    ('סופרים', 'person', ['Q36180'], 20),
    ('משוררים', 'person', ['Q49757'], 20),
    ('מלחינים', 'person', ['Q36834'], 20),
    ('ציירים', 'person', ['Q1028181'], 20),
    # scientist, physicist, chemist, mathematician, biologist, astronomer
    ('מדענים', 'person', ['Q901', 'Q169470', 'Q593644', 'Q170790', 'Q864503', 'Q11063'], 20),
]
HEWIKI = '?article schema:about ?item ; schema:isPartOf <https://he.wikipedia.org/> .'
IN_ORDER = 'hint:Query hint:optimizer "None" .'   # evaluate as written: much faster here
LABEL_OK = re.compile(r"^[א-ת][א-ת'\"׳״ -]*$")


def query(sparql, timeout=120):
    data = urllib.parse.urlencode({'query': sparql, 'format': 'json'}).encode()
    req = urllib.request.Request(ENDPOINT, data=data, method='POST', headers={
        'User-Agent': USER_AGENT, 'Accept': 'application/sparql-results+json'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)['results']['bindings']
        except Exception as e:       # rate limit, timeout or a cut-off reply: wait and retry
            if attempt == 3:
                raise
            print(f'    retrying ({str(e)[:80]})', file=sys.stderr)
            time.sleep(15 * (attempt + 1))
        finally:
            time.sleep(1)


def qid(uri):
    return uri.rsplit('/', 1)[1]


def subclasses(root):
    return [qid(r['c']['value']) for r in query(f'SELECT ?c WHERE {{ ?c wdt:P279* wd:{root} . }}')]


def members(kind, ids, min_links):
    """{qid: (sitelinks, Hebrew article URL)}"""
    found = {}
    for root in ids:
        if kind == 'person':
            where = f'?item wdt:P106 wd:{root} .'
        else:
            classes = ' '.join(f'wd:{c}' for c in subclasses(root))
            link = 'wdt:P31' if kind == 'place' else 'wdt:P31|wdt:P279'
            where = f'VALUES ?cls {{ {classes} }} ?item {link} ?cls .'
        rows = query(f"""SELECT DISTINCT ?item ?links ?article WHERE {{ {where}
            ?item wikibase:sitelinks ?links . FILTER(?links >= {min_links}) {HEWIKI} {IN_ORDER} }}""")
        for r in rows:
            found[qid(r['item']['value'])] = (int(r['links']['value']), r['article']['value'])
    return found


def labels(qids):
    """{qid: (Hebrew label, Hebrew description)}"""
    out = {}
    qids = list(qids)
    for start in range(0, len(qids), 300):
        values = ' '.join(f'wd:{q}' for q in qids[start:start + 300])
        for r in query(f"""SELECT ?item ?label ?desc WHERE {{ VALUES ?item {{ {values} }}
                ?item rdfs:label ?label . FILTER(LANG(?label) = "he")
                OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "he") }} }}"""):
            out[qid(r['item']['value'])] = (r['label']['value'].strip(), r.get('desc', {}).get('value', '').strip())
    return out


ORDINALS = {'הראשון', 'השני', 'השלישי', 'הרביעי', 'החמישי', 'השישי', 'השביעי', 'השמיני', 'התשיעי',
            'העשירי', 'עשר', 'הראשונה', 'השנייה', 'השלישית'}
PARTICLES = {'ואן', 'פון', 'דה', 'די', 'דל', 'לה', 'בן', 'בר', 'אבן', 'אל', 'דו', 'ון', 'פאן'}


def surname(label):
    """A person's surname: the last word, with a particle before it (ואן גוך,
    בן גוריון). A ruler's name with an ordinal (יוחנן פאולוס השני) has no
    surname: the whole name."""
    words = label.split()
    if len(words) < 2 or words[-1] in ORDINALS:
        return label
    if len(words) > 2 and words[-2] in PARTICLES:
        return ' '.join(words[-2:])
    return words[-1]


def suggested_answer(kind, label):
    """The answer offered in 🧭: a person's surname, otherwise the name
    itself; as written (final letters), or '' if it can't be one."""
    return collection.written_form(surname(label) if kind == 'person' else label)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--only', help='comma-separated categories (the others are kept from the last run)')
    args = parser.parse_args()
    only = set(args.only.split(',')) if args.only else None
    freq = W.read_freq()
    old = [r for r in WD.read_candidates() if only and r['category'] not in only]
    rows, seen = [], {r['qid'] for r in old if r.get('qid')}
    for name, kind, ids, min_links in CATEGORIES:
        if only and name not in only:
            continue
        print(f'{name}: ', end='', flush=True)
        found = {q: v for q, v in members(kind, ids, min_links).items() if q not in seen}
        names = labels(found)
        kept = 0
        for q, (links, article) in found.items():
            label, desc = names.get(q, ('', ''))
            answer = suggested_answer(kind, label) if LABEL_OK.match(label) else ''
            grid = collection.grid_form(answer)
            # A clue is needed, and it must not give the answer away
            if not answer or not desc or not 2 <= len(grid) <= 12 or W.leaks(grid, desc):
                continue
            seen.add(q)
            rows.append({'word': label, 'answer': answer, 'category': name, 'description': desc,
                         'sitelinks': links, 'freq': freq.get(answer, 0),
                         'qid': q, 'article': urllib.parse.unquote(article)})
            kept += 1
        print(f'{len(found)} items, {kept} kept')
    WD.write_candidates(old + rows)
    print(f'wrote {len(old) + len(rows)} candidates to {os.path.relpath(WD.CANDIDATES, ROOT)}')


if __name__ == '__main__':
    main()
