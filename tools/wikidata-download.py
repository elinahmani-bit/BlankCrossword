#!/usr/bin/env python3
"""Download the Wikidata candidates for the 🧭 page, best known first.

    python3 tools/wikidata-download.py [--only ערים,הרים]

For each category, asks Wikidata's free public query service for the items
that have an article in Hebrew Wikipedia and in at least a few other languages,
with their sitelinks (in how many languages Wikipedia has an article on them),
then their Hebrew label and description. Writes data/wikidata-candidates.tsv
(see generator/wikidata.py); decisions made in 🧭 are kept, since they're
matched by name. Takes about 10 minutes; no AI, no cost.

Nature and science (animals, plants, diseases, organs, minerals, compounds,
units) go to QLever (qlever.dev, a free public Wikidata engine): walking the
tree of life is too heavy for the main query service's 60 seconds. Animals and
plants are kept at the species, genus or subspecies level (not families:
שפתניים).

Places in Israel (and the Golan) need no other language for mountains, rivers
and cities: an Israeli hill or stream rarely has articles abroad, yet a Hebrew
solver knows it. They're marked (israel = 1) and get a fame bonus.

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
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'helper'))   # the generator package
from generator import collection  # noqa: E402
from generator import wikidata as WD  # noqa: E402
from generator import wikipedia as W  # noqa: E402

ENDPOINT = 'https://query.wikidata.org/sparql'
QLEVER = 'https://qlever.dev/api/wikidata'
QLEVER_PREFIXES = '''PREFIX wd: <http://www.wikidata.org/entity/> PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX wikibase: <http://wikiba.se/ontology#> PREFIX schema: <http://schema.org/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> '''
USER_AGENT = 'BlankCrossword/1.0 (Hebrew crossword word list; python-urllib)'

# (name, kind, Wikidata ids, minimum sitelinks[, ids to leave out])
#   place: an instance of the class or of any kind of it (Paris: capital → city)
#   thing: the item is itself a kind of the class (guitar → instrument), or an instance
#   person: a human whose occupation is one of these
#   taxon: a species, genus or subspecies under these taxa (QLever)
#   science: like thing, any depth (QLever)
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
    ('יונקים', 'taxon', ['Q7377'], 20),
    ('עופות', 'taxon', ['Q5113'], 20),
    # ray-finned and cartilaginous fish
    ('דגים', 'taxon', ['Q127282', 'Q25371'], 20),
    # without the birds, which Wikidata files under the reptiles
    ('זוחלים ודו-חיים', 'taxon', ['Q10811', 'Q10908'], 20, ['Q5113']),
    ('חרקים', 'taxon', ['Q1390'], 15),
    ('צמחים', 'taxon', ['Q756'], 20),
    ('מחלות', 'science', ['Q12136'], 20),
    ('איברים', 'science', ['Q712378'], 10),
    ('מינרלים', 'science', ['Q7946'], 10),
    ('תרכובות כימיות', 'science', ['Q11173'], 25),
    # without currencies and historical periods
    ('יחידות מידה', 'science', ['Q47574'], 10, ['Q8142', 'Q11514315']),
]
TAXON_RANKS = '?item wdt:P105 ?rank . VALUES ?rank { wd:Q7432 wd:Q34740 wd:Q68947 }'   # species, genus, subspecies
# Categories whose places in Israel are kept with a Hebrew article alone
ISRAEL_TOO = {'ערים', 'נהרות', 'הרים'}
HEWIKI = '?article schema:about ?item ; schema:isPartOf <https://he.wikipedia.org/> .'
IN_ORDER = 'hint:Query hint:optimizer "None" .'   # evaluate as written: much faster here
NIQQUD = re.compile('[\u0591-\u05c7]')   # vowel points and cantillation (טוֹר)
LABEL_OK = re.compile(r"^[א-ת][א-ת'\"׳״ -]*$")


def wait_and_say(error, attempt):
    """Before a retry: as long as a rate limit asks (Retry-After), else longer each time"""
    wait = 15 * (attempt + 1)
    if isinstance(error, urllib.error.HTTPError) and error.code == 429:
        try:
            wait = max(wait, int(error.headers.get('Retry-After', 60)))
        except ValueError:
            wait = max(wait, 60)
    print(f'    retrying in {wait}s ({str(error)[:80]})', file=sys.stderr)
    time.sleep(wait)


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
            wait_and_say(e, attempt)
        finally:
            time.sleep(1)


def qlever(sparql, timeout=300):
    """QLever rate-limits a run of heavy queries: up to 8 tries, waiting
    longer each time (a minute, two, four... at most 10)"""
    data = urllib.parse.urlencode({'query': QLEVER_PREFIXES + sparql}).encode()
    req = urllib.request.Request(QLEVER, data=data, method='POST', headers={
        'User-Agent': USER_AGENT, 'Accept': 'application/sparql-results+json'})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                result = json.load(resp)['results']['bindings']
            time.sleep(20)       # a pause between heavy queries, to stay under the limit
            return result
        except Exception as e:
            if attempt == 7:
                raise
            wait = min(600, 60 * 2 ** attempt)
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                try:
                    wait = max(wait, int(e.headers.get('Retry-After', 0)))
                except ValueError:
                    pass
            print(f'    retrying in {wait}s ({str(e)[:80]})', file=sys.stderr, flush=True)
            time.sleep(wait)


def qlever_members(kind, ids, min_links, leave_out=()):
    """({qid: (sitelinks, Hebrew article URL)}, {qid: (Hebrew label, description)})
    for the taxon and science kinds: the labels come in the same query, which
    spares the main service (it rate-limits many label lookups)"""
    if kind == 'taxon':
        under = lambda root: f'?item wdt:P171+ wd:{root} .'
        rank = TAXON_RANKS
    else:
        under = lambda root: f'?item (wdt:P31|wdt:P279)/wdt:P279* wd:{root} .'
        rank = ''
    where = '{ ' + ' } UNION { '.join(under(r) for r in ids) + ' }'
    where += ''.join(f' MINUS {{ {under(r)} }}' for r in leave_out)
    rows = qlever(f"""SELECT DISTINCT ?item ?links ?article ?label ?desc WHERE {{ {where} {rank}
        ?item wikibase:sitelinks ?links . FILTER(?links >= {min_links}) {HEWIKI}
        ?item rdfs:label ?label . FILTER(LANG(?label) = "he")
        OPTIONAL {{ ?item schema:description ?desc . FILTER(LANG(?desc) = "he") }} }}""")
    found, names = {}, {}
    for r in rows:
        q = qid(r['item']['value'])
        found[q] = (int(r['links']['value']), r['article']['value'])
        names[q] = (NIQQUD.sub('', r['label']['value']).strip(), r.get('desc', {}).get('value', '').strip())
    return found, names


def qid(uri):
    return uri.rsplit('/', 1)[1]


def subclasses(root):
    return [qid(r['c']['value']) for r in query(f'SELECT ?c WHERE {{ ?c wdt:P279* wd:{root} . }}')]


def members(kind, ids, min_links, israel=False):
    """{qid: (sitelinks, Hebrew article URL)}; with israel, the places in
    Israel with any number of sitelinks"""
    found = {}
    for root in ids:
        if kind == 'person':
            where = f'?item wdt:P106 wd:{root} .'
        else:
            classes = ' '.join(f'wd:{c}' for c in subclasses(root))
            link = 'wdt:P31' if kind == 'place' else 'wdt:P31|wdt:P279'
            where = f'VALUES ?cls {{ {classes} }} ?item {link} ?cls .'
        if not israel:
            wheres = [f'{where} ?item wikibase:sitelinks ?links . FILTER(?links >= {min_links})']
        else:
            # In Israel, and in the Golan (some of its places name only Syria as
            # the country). Two queries, each in the order that runs fast: the
            # country after the class; the few Golan places before it.
            wheres = [f'{where} ?item wdt:P17 wd:Q801 . ?item wikibase:sitelinks ?links .',
                      f'?item wdt:P131+ wd:Q83210 . {where} ?item wikibase:sitelinks ?links .']
        for w in wheres:
            for r in query(f'SELECT DISTINCT ?item ?links ?article WHERE {{ {w} {HEWIKI} {IN_ORDER} }}'):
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
            out[qid(r['item']['value'])] = (NIQQUD.sub('', r['label']['value']).strip(),
                                            r.get('desc', {}).get('value', '').strip())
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


# A place name's kind (נחל סנאים), and the words in a description that say it
KINDS = {'נחל': ('נחל', 'ואדי', 'יובל'), 'ואדי': ('ואדי', 'נחל'), 'נהר': ('נהר', 'יובל'), 'הנהר': ('נהר', 'יובל'),
         'הר': ('הר', 'פסגה', 'רכס'), 'פסגת': ('פסגה', 'הר'), 'גבעת': ('גבעה', 'הר'), 'רכס': ('רכס',),
         'האי': ('אי',), 'אי': ('אי',)}


def without_kind(label, desc):
    """The name without its kind when the description already says it:
    נחל סנאים, "נחל בישראל" → סנאים (the full name is shown under it, and
    kept in the pair's 'where'). Otherwise the label as is - also when the
    rest starts with the article (הר הכרמל, הר השולחן)."""
    first, _, rest = label.partition(' ')
    if rest.startswith('ה'):
        return label
    words = set(re.findall(r'[א-ת]+', desc))
    if first in KINDS and len(collection.grid_form(rest)) >= 2 \
            and any(w in words or 'ה' + w in words for w in KINDS[first]) \
            and not W.leaks(collection.grid_form(rest), desc):
        return rest
    return label


COMMON = re.compile(r'\s+(מצוי|מצויה|מצויים|מצויות)$')


def without_common(label, desc):
    """A species without "מצוי" (the common one): קרפיון מצוי → קרפיון, as
    a crossword names it; not when the rest is in the description."""
    rest = COMMON.sub('', label)
    if rest != label and len(collection.grid_form(rest)) >= 2 and not W.leaks(collection.grid_form(rest), desc):
        return rest
    return label


def suggested_answer(kind, label, desc=''):
    """The answer offered in 🧭: a person's surname, a place without its
    kind (see without_kind), a species without מצוי (see without_common),
    otherwise the name itself; as written (final letters), or '' if it
    can't be one."""
    return collection.written_form(surname(label) if kind == 'person' else
                                   without_kind(label, desc) if kind == 'place' else
                                   without_common(label, desc) if kind == 'taxon' else label)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--only', help='comma-separated categories (the others are kept from the last run)')
    args = parser.parse_args()
    only = set(args.only.split(',')) if args.only else None
    freq = W.read_freq()
    previous = WD.read_candidates()
    old = [r for r in previous if only and r['category'] not in only]
    done = set()
    rows, seen = [], {r['qid'] for r in old if r.get('qid')}
    for name, kind, ids, min_links, *leave_out in CATEGORIES:
        if only and name not in only:
            continue
        print(f'{name}: ', end='', flush=True)
        names = None
        if kind in ('taxon', 'science'):
            found, names = qlever_members(kind, ids, min_links, *leave_out)
        else:
            found = members(kind, ids, min_links)
        local = members(kind, ids, min_links, israel=True) if name in ISRAEL_TOO else {}
        found = {q: v for q, v in {**found, **local}.items() if q not in seen}
        names = names if names is not None else labels(found)
        kept = 0
        for q, (links, article) in found.items():
            label, desc = names.get(q, ('', ''))
            answer = suggested_answer(kind, label, desc) if LABEL_OK.match(label) else ''
            grid = collection.grid_form(answer)
            # A clue is needed, and it must not give the answer away
            if not answer or not desc or not 2 <= len(grid) <= 12 or W.leaks(grid, desc):
                continue
            seen.add(q)
            rows.append({'word': label, 'answer': answer, 'category': name, 'description': desc,
                         'sitelinks': links, 'freq': freq.get(answer, 0),
                         'qid': q, 'article': urllib.parse.unquote(article), 'israel': '1' if q in local else ''})
            kept += 1
        print(f'{len(found)} items' + (f' ({len(local)} in Israel)' if local else '') + f', {kept} kept')
        # Saved after each category, so a failure later keeps what was done
        # (and the categories not reached yet keep their previous rows)
        done.add(name)
        pending = [r for r in previous if r['category'] not in done and (not only or r['category'] in only)]
        WD.write_candidates(pending + old + rows)
    print(f'wrote {len(old) + len(rows)} candidates to {os.path.relpath(WD.CANDIDATES, ROOT)}')
    print(f'result: candidates {len(old) + len(rows)}, new {len(rows)}')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nstopped; the categories done so far are saved', flush=True)
        print('result: stopped', flush=True)
        sys.exit(130)
