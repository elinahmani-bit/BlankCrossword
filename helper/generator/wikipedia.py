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
import json
import math
import os
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import blocklists
from . import collection

ROOT = collection.ROOT
SOURCE = os.path.join(ROOT, 'Wikipedia', 'categories', 'all_categorized.csv')
FREQ = os.path.join(ROOT, 'data', 'he_freq_50k.txt')
SKIPPED = os.path.join(ROOT, 'data', 'wikipedia-skipped.tsv')
PREVIEW = os.path.join(ROOT, 'data', 'wikipedia-preview.tsv')   # waiting for review in 📚 (--preview)
PREVIEW_FIELDS = ['answer', 'title', 'clue', 'definition', 'category', 'verdict', 'reason', 'date']
CATEGORY = 'מושגים ושמות עצם'
MIN_LEN, MAX_LEN = 3, 7          # the default length range (--min-len, --max-len)
SHORTEST = 2                     # the shortest answer a run may ask for (אי, קן, טל)
MAX_CLUE_LEN = 40
FINALS = str.maketrans('םןץףך', 'מנצפכ')
NIQQUD = re.compile('[֑-ׇ]')
# Definitions that don't define anything, or define a name
STUB = re.compile(r'^קטגוריה:|שם משפחה|שמות משפחה|שם פרטי|שמות פרטיים')
WORD = re.compile(r'^[א-ת]+$')

PROMPT = os.path.join(ROOT, 'docs', 'prompts', 'wikipedia.md')   # editable


def system_prompt(path=None):
    """The prompt file, without its <!-- comments -->."""
    with open(path or PROMPT, encoding='utf-8') as f:
        return re.sub(r'<!--.*?-->', '', f.read(), flags=re.S).strip()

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


def read_skipped(path=None):
    path = path or SKIPPED
    if not os.path.exists(path):
        return set()
    with open(path, encoding='utf-8') as f:
        return {line.split('\t', 1)[0] for line in f if line.strip() and not line.startswith('#')}


def append_skipped(entries, path=None):
    """entries: (answer, reason, title)."""
    path = path or SKIPPED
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


def candidates(rows, exclude, category=CATEGORY, max_len=MAX_LEN, words=1, min_len=MIN_LEN):
    """The category's possible entries, one per answer: a title of up to
    `words` words (Hebrew letters, single spaces) whose letters number min_len
    to max_len, with a real definition (not a surname, first name or placeholder).
    {answer: {'answer', 'title', 'definition'}}; answer is the grid form."""
    out = {}
    title_re = re.compile(r'^[א-ת]+( [א-ת]+){0,%d}$' % (max(1, words) - 1))
    for row in rows:
        if category_key(row.get('Category')) != category_key(category):
            continue
        title, answer = row['Word'].strip(), row['Grid_Format'].strip().translate(FINALS)
        definition = clean(row.get('Definition', ''))
        if (not title_re.match(title) or not WORD.match(answer) or not max(SHORTEST, min_len) <= len(answer) <= max_len
                or answer in exclude or answer in out or not definition or STUB.search(definition)):
            continue
        out[answer] = {'answer': answer, 'title': title, 'definition': definition}
    return out


def fame_score(entry, fame):
    """log2 of the article's sitelinks (bot-made wikis left out), plus
    ISRAEL_BONUS when the definition is about Israel (an Israeli village has
    few articles abroad); None when not looked up yet."""
    links = fame.get(entry['title'])
    if links is None:
        return None
    return math.log2(1 + links) + (ISRAEL_BONUS if ISRAELI.search(entry['definition']) else 0)


def select(rows, count, freq, exclude, category=CATEGORY, rank='fame', fame=None, max_len=MAX_LEN, words=1,
           min_len=MIN_LEN):
    """The `count` best new entries of the category: [{'answer', 'title',
    'definition'}]. rank='fame': by fame_score (fame: {title: sitelinks}, see
    fetch_fame; entries not looked up come last); rank='freq': only words in
    the subtitle frequency list, most common first (the original rule)."""
    entries = candidates(rows, exclude, category, max_len, words, min_len).values()
    if rank == 'freq':
        ranked = sorted(((freq[e['title']], e) for e in entries if freq.get(e['title'], 0) > 0),
                        key=lambda se: (-se[0], se[1]['answer']))
    else:
        fame = fame or {}
        scored = [(fame_score(e, fame), e) for e in entries]
        ranked = sorted(scored, key=lambda se: (se[0] is None, -(se[0] or 0), se[1]['answer']))
    return [e for _, e in ranked[:count]]


# ----- Fame: each article's sitelinks, from Wikidata (cached) -----
FAME = os.path.join(ROOT, 'data', 'wikipedia-fame.tsv')
ISRAEL_BONUS = 2
ISRAELI = re.compile(r'ישראל|ישראלי')
BOT_WIKIS = {'cebwiki', 'warwiki', 'commonswiki', 'specieswiki', 'metawiki', 'wikidatawiki',
             'mediawikiwiki', 'sourceswiki', 'outreachwiki', 'wikimaniawiki'}
USER_AGENT = 'BlankCrossword/1.0 (Hebrew crossword word list; python-urllib)'


def read_fame(path=None):
    """{title: sitelinks} (0 for an article Wikidata doesn't know)"""
    path = path or FAME
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return {p[0]: int(p[1]) for p in (line.rstrip('\n').split('\t') for line in f)
                if len(p) >= 2 and p[1].isdigit()}


def sitelinks(titles, timeout=30):
    """{title: sitelinks} for up to 50 Hebrew Wikipedia titles (Wikidata's
    wbgetentities; looked up at call time, so tests can replace it)."""
    url = 'https://www.wikidata.org/w/api.php?' + urllib.parse.urlencode({
        'action': 'wbgetentities', 'sites': 'hewiki', 'titles': '|'.join(titles), 'props': 'sitelinks', 'format': 'json'})
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                entities = json.load(resp).get('entities', {})
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 7:
                raise
            wait = int(e.headers.get('Retry-After') or 0) or min(300, 15 * 2 ** attempt)
            print(f'  Wikidata asks to slow down; waiting {wait} s...', flush=True)
            time.sleep(wait)
    found = {t: 0 for t in titles}
    for e in entities.values():
        links = e.get('sitelinks', {})
        title = links.get('hewiki', {}).get('title')
        if title in found:
            found[title] = sum(1 for k in links if k.endswith('wiki') and k not in BOT_WIKIS)
    return found


QLEVER = 'https://qlever.dev/api/wikidata'
QLEVER_FAME = """PREFIX schema: <http://schema.org/> PREFIX wikibase: <http://wikiba.se/ontology#>
SELECT ?title (COUNT(DISTINCT ?site) AS ?n) WHERE {
  ?he schema:about ?item ; schema:isPartOf <https://he.wikipedia.org/> ; schema:name ?title .
  ?other schema:about ?item ; schema:isPartOf ?site .
  ?site wikibase:wikiGroup "wikipedia" .
  FILTER(?site != <https://ceb.wikipedia.org/> && ?site != <https://war.wikipedia.org/>)
} GROUP BY ?title"""


def fame_complete(path=None):
    """The cache comes from a full fetch (its first line says so)."""
    path = path or FAME
    if not os.path.exists(path):
        return False
    with open(path, encoding='utf-8') as f:
        return f.readline().startswith('#complete')


def all_sitelinks(timeout=900, log=print):
    """{title: sitelinks} for every Hebrew Wikipedia article, in one QLever
    query (about 2 minutes, ~550k titles; the same counts as sitelinks()).
    Looked up at call time, so tests can replace it."""
    data = urllib.parse.urlencode({'query': QLEVER_FAME}).encode()
    req = urllib.request.Request(QLEVER, data=data, method='POST', headers={
        'User-Agent': USER_AGENT, 'Accept': 'application/sparql-results+json'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                bindings = json.load(resp)['results']['bindings']
            return {b['title']['value']: int(b['n']['value']) for b in bindings}
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == 3:
                raise
            wait = int(e.headers.get('Retry-After') or 0) or 60 * (attempt + 1)
            log(f'  QLever asks to wait; waiting {wait} s...')
            time.sleep(wait)


def write_fame(fame, path=None):
    """The whole cache, marked complete (a full QLever fetch): a title it
    lacks has no Wikidata item, so it counts as 0 without another fetch."""
    path = path or FAME
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(f'#complete\t{datetime.date.today().isoformat()}\n')
        f.writelines(f'{t}\t{n}\n' for t, n in fame.items())
    os.replace(tmp, path)


def fetch_fame(titles, path=None, log=print, refresh=False):
    """The fame cache, completed for the titles: when some are missing (or
    refresh), one QLever query fetches every Hebrew article's sitelinks and
    replaces the cache; a title it doesn't know (no Wikidata item) gets 0.
    If QLever fails, the missing titles are looked up 50 at a time instead."""
    path = path or FAME
    fame = read_fame(path)
    todo = {t for t in titles if t not in fame}
    if not todo and not refresh:
        return fame
    if todo and not refresh and fame_complete(path):
        return {**fame, **{t: 0 for t in todo}}        # not in Wikidata: no fame
    log(f'fetching the fame of all Hebrew Wikipedia articles from QLever (one query, about 2 minutes)...')
    try:
        fresh = all_sitelinks(log=log)
    except (OSError, ValueError, KeyError) as e:
        log(f'  QLever failed ({e}); looking up the {len(todo)} missing titles on Wikidata instead')
        return fetch_fame_slowly(todo, path, log)
    fame = {**fame, **fresh, **{t: 0 for t in todo if t not in fresh}}
    write_fame(fame, path)
    log(f'  {len(fresh)} articles; saved in {path}')
    return fame


def fetch_fame_slowly(titles, path=None, log=print):
    """The fallback: look up the titles not in the cache yet on Wikidata's API
    (50 per request, 2 seconds between; it rate-limits), appending to the
    cache as it goes. Returns the whole cache."""
    path = path or FAME
    fame = read_fame(path)
    todo = sorted({t for t in titles if t not in fame})
    if todo:
        log(f'looking up the fame of {len(todo)} articles on Wikidata (about {len(todo) // 50 + 1} requests)...')
    with open(path, 'a', encoding='utf-8') as f:
        for start in range(0, len(todo), 50):
            part = sitelinks(todo[start:start + 50])
            for title, n in part.items():
                f.write(f'{title}\t{n}\n')
                fame[title] = n
            f.flush()
            if start + 50 < len(todo):
                time.sleep(2)
    return fame


def leaks(answer, clue):
    """The clue gives the answer away: it contains it (as written, any final
    forms); a 2-letter answer only as a word of its own (קן in "קן ציפור", not in "קנה")."""
    if len(answer) < 3:
        return len(answer) == 2 and answer in {w.translate(FINALS) for w in re.findall(r'[א-ת]+', clue)}
    return answer in clue.translate(FINALS)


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


def user_prompt(entries, examples, category=CATEGORY):
    lines = [f'Category: {category}', '', 'Example clues from the newspaper (answer — clue):']
    lines += [f'{e["answer"]} — {e["clue"]}' for e in examples]
    lines += ['', 'Entries (id. answer — Wikipedia definition):']
    lines += [f'{i}. {e["title"]} — {e["definition"]}' for i, e in enumerate(entries)]
    return '\n'.join(lines)


def shorten(entries, run, examples=(), batch=50, log=print, category=CATEGORY, on_batch=None):
    """(accepted, rejected, cost): accepted = [(entry, clue)], rejected = [(entry, reason)].
    run(system, user, schema) -> (data, cost) is the Claude call; on_batch(accepted,
    rejected), if given, gets each batch's results as soon as it's done (to save them)."""
    accepted, rejected, total = [], [], 0.0
    system = system_prompt()
    for start in range(0, len(entries), batch):
        part = entries[start:start + batch]
        got_a, got_r = len(accepted), len(rejected)
        data, cost = run(system, user_prompt(part, examples, category), SCHEMA)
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
        if on_batch:
            on_batch(accepted[got_a:], rejected[got_r:])
        log(f'  batch {start // batch + 1} of {(len(entries) + batch - 1) // batch}: {len(part)} entries, ${cost or 0:.2f}')
    return accepted, rejected, total


def examples_from(rows, n=40, rng=None):
    puzzle_rows = [r for r in rows if r['source'] == 'puzzle']
    return (rng or random.Random()).sample(puzzle_rows, min(n, len(puzzle_rows)))


def read_source(path=SOURCE):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def excluded(collection_rows, skipped_path=None, preview_path=None):
    """Answers never to pick: already collected, rejected before, waiting for
    review, or in the word lists."""
    return ({collection.grid_form(r['answer']) for r in collection_rows} | {a.translate(FINALS) for a in read_skipped(skipped_path)}
            | set(read_preview(preview_path)) | set(blocklists.read_all()))


# ----- The waiting area (--preview): reviewed in 📚 before adopting -----
_preview_lock = threading.Lock()


def read_preview(path=None):
    """{answer (grid form): row}"""
    path = path or PREVIEW
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8', newline='') as f:
        return {r['answer']: r for r in csv.DictReader(f, delimiter='\t')}


def write_preview(items, path=None):
    path = path or PREVIEW
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, PREVIEW_FIELDS, delimiter='\t', lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(items.values())
    os.replace(tmp, path)


def add_preview(accepted, rejected, category, path=None):
    """A --preview run's results: accepted = [(entry, clue)], rejected = [(entry, reason)]."""
    today = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    with _preview_lock:
        items = read_preview(path)
        for entry, clue, verdict, reason in ([(e, c, 'keep', '') for e, c in accepted]
                                             + [(e, '', 'reject', r) for e, r in rejected]):
            items[entry['answer']] = {'answer': entry['answer'], 'title': entry['title'], 'clue': clue,
                                      'definition': entry['definition'], 'category': category,
                                      'verdict': verdict, 'reason': clean(reason), 'date': today}
        write_preview(items, path)


def adopt(answer, clue, path=None, collection_path=None, written=None):
    """A waiting item goes into the collection (source wikipedia) with the clue
    as given (maybe edited), and the answer as written (default: the article's
    title; edited e.g. to drop a leading ה: הכנרת → כנרת). Returns the new row."""
    with _preview_lock:
        items = read_preview(path)
        item = items.get(answer)
        if not item or item['verdict'] == 'dismissed':
            raise collection.EditError('הפריט כבר לא ממתין')
        clue = clean(clue)
        written = ' '.join(str(written or '').split()) or item['title']
        grid = collection.grid_form(written)
        if not grid:
            raise collection.EditError('חסרה תשובה')
        problem = clue_problem(grid, clue)
        if problem:
            raise collection.EditError({'no clue': 'חסרה הגדרה', 'clue too long': f'ההגדרה ארוכה מ-{MAX_CLUE_LEN} תווים',
                                        'clue contains the answer': 'ההגדרה מכילה את התשובה'}.get(problem, problem))
        added, _ = collection.add_many(written, clue, collection_path, source='wikipedia', where=item['title'])
        del items[answer]
        write_preview(items, path)
        return added[0]


REJECTED_BY_ME = 'נדחה בסקירה'


def reject_waiting(answer, path=None, skipped_path=None):
    """A waiting item is rejected: it goes to the skipped list, never offered
    again; it stays in the waiting file marked 'dismissed', so 🧭 can show it
    in its "rejected" view and bring it back (restore_waiting)."""
    with _preview_lock:
        items = read_preview(path)
        item = items.get(answer)
        if not item or item['verdict'] == 'dismissed':
            raise collection.EditError('הפריט כבר לא ממתין')
        append_skipped([(answer, REJECTED_BY_ME, item['title'])], skipped_path)
        item.update(verdict='dismissed', reason=REJECTED_BY_ME)
        write_preview(items, path)


def remove_skipped(answer, path=None):
    """An answer may be offered again: its lines leave the skipped list."""
    path = path or SKIPPED
    if not os.path.exists(path):
        return 0
    with open(path, encoding='utf-8') as f:
        lines = f.readlines()
    keep = [line for line in lines if line.startswith('#') or line.split('\t', 1)[0].translate(FINALS) != answer]
    if len(keep) != len(lines):
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.writelines(keep)
        os.replace(tmp, path)
    return len(lines) - len(keep)


def restore_waiting(answer, path=None, skipped_path=None):
    """↩ in 🧭: a rejected item (by Claude, or by you) waits again. One you
    rejected leaves the skipped list; one Claude rejected has no clue yet."""
    with _preview_lock:
        items = read_preview(path)
        item = items.get(answer)
        if not item or item['verdict'] == 'keep':
            raise collection.EditError('הפריט לא נמצא בין הנדחים')
        if item['verdict'] == 'dismissed':
            remove_skipped(answer, skipped_path)
        item.update(verdict='keep', reason='')
        write_preview(items, path)


def return_to_waiting(answer, clue, path=None, collection_path=None):
    """↩ on a Wikipedia pair in 🧭: out of the collection (not forgotten) and
    back to the waiting items, with its clue. Needs the article in the source,
    for its definition and category."""
    rows = collection.read(collection_path or collection.PATH)
    row = next((r for r in rows if r['answer'] == answer and r['clue'] == clue), None)
    if not row or row['source'] != 'wikipedia':
        raise collection.EditError('רק צמד מוויקיפדיה אפשר להחזיר כך')
    article = source_by_title().get(row['where'])
    if not article:
        raise collection.EditError('הערך לא נמצא בקובץ המקור של ויקיפדיה')
    collection.delete(answer, clue, collection_path, forget=False)
    grid = collection.grid_form(article['Word'])
    add_preview([({'answer': grid, 'title': article['Word'], 'definition': article['Definition']}, clue)], [],
                article['Category'], path)
    return grid


def source_by_title(path=None):
    """{article title: its source row}, from the cached source ({} without it)."""
    if not os.path.exists(path or SOURCE):
        return {}
    rows = cached_source(path)
    if _source_cache.get('by_title_of') is not rows:
        _source_cache.update(by_title_of=rows, by_title={r['Word']: r for r in rows})
    return _source_cache['by_title']


_fame_cache = {}


def cached_fame(path=None):
    """The fame cache (550k lines), read once until the file changes."""
    path = path or FAME
    if not os.path.exists(path):
        return {}
    stamp = (path, os.path.getmtime(path))
    if _fame_cache.get('stamp') != stamp:
        _fame_cache.update(stamp=stamp, fame=read_fame(path))
    return _fame_cache['fame']


def review_items(collection_rows, path=None, source_path=None, fame_path=None):
    """The Wikipedia side of 🧭, in the shape of wikidata.candidates:
    [{source, id, key, word, answer, description, definition, category, reason,
    date, sitelinks, freq, article, fame, status, pairs}]. status: 'open' (waiting,
    Claude kept it), 'rejected' (by Claude, or by you: reason says), 'added'
    (one item per article with Wikipedia pairs in the collection). key: the
    waiting item's answer, for the actions. pairs: the collection's pairs for
    the word, own: added from this article."""
    blocked = set(blocklists.read_all())
    fame = cached_fame(fame_path)
    by_grid, by_title = {}, {}
    for r in collection_rows:
        pair = {'answer': r['answer'], 'clue': r['clue'], 'source': r['source']}
        by_grid.setdefault(collection.grid_form(r['answer']), []).append(pair)
        if r['source'] == 'wikipedia':
            by_title.setdefault(r['where'], []).append(pair)

    def item(title, grid, definition, category, **more):
        own = by_title.get(title, [])
        found = by_grid.get(grid, []) + [p for p in own if p not in by_grid.get(grid, [])]
        links = fame.get(title) or 0
        score = fame_score({'title': title, 'definition': definition}, fame) or 0
        return {'source': 'wikipedia', 'id': f'wikipedia\t{title}', 'word': title, 'answer': title,
                'definition': definition, 'category': category, 'sitelinks': links, 'freq': 0, 'israel': '',
                'article': 'https://he.wikipedia.org/wiki/' + title.replace(' ', '_'),   # as Wikidata's (not encoded)
                'fame': round(score, 2), 'pairs': [{**p, 'own': any(p is o for o in own)} for p in found], **more}

    out = []
    waiting_titles = set()
    for key, x in read_preview(path).items():
        if key in blocked:
            continue
        waiting_titles.add(x['title'])
        status = 'open' if x['verdict'] == 'keep' else 'rejected'
        reason = '' if status == 'open' else (x['reason'] if x['verdict'] == 'dismissed' else f"Claude: {x['reason']}")
        out.append(item(x['title'], key, x['definition'], x['category'], key=key, description=x['clue'],
                        status=status, reason=reason, date=x['date']))
    if by_title:
        source = source_by_title(source_path)
        for title, pairs in by_title.items():
            if title in waiting_titles:
                continue
            article = source.get(title, {})
            added = item(title, collection.grid_form(title), article.get('Definition', ''),
                         article.get('Category', ''), key='', description='', status='added', reason='', date='')
            added['answer'] = pairs[0]['answer']     # as written in the collection (הכנרת → כנרת)
            out.append(added)
    out.sort(key=lambda r: -r['fame'])
    return out


# ----- Category stats -----
_source_cache = {}


def cached_source(path=None):
    """The source rows, read once (117k rows) until the file changes."""
    path = path or SOURCE
    stamp = (path, os.path.getmtime(path))
    if _source_cache.get('stamp') != stamp:
        _source_cache.update(stamp=stamp, rows=read_source(path))
    return _source_cache['rows']


def stats(source, collection_rows, freq, skipped_path=None, preview_path=None, max_len=MAX_LEN, words=1,
          min_len=MIN_LEN):
    """[{category, entries, eligible, collected, rejected, waiting, left}] per
    category: eligible = one word, 3-7 letters, a real definition (what
    select can pick); collected = already in the collection (from any source);
    rejected = skipped before or on a word list; waiting = in the preview."""
    have = {collection.grid_form(r['answer']) for r in collection_rows}
    rejected = {a.translate(FINALS) for a in read_skipped(skipped_path)} | set(blocklists.read_all())
    waiting = set(read_preview(preview_path))
    counts = {}
    for row in source:
        counts[row.get('Category', '')] = counts.get(row.get('Category', ''), 0) + 1
    out = []
    for category, entries in sorted(counts.items(), key=lambda kv: -kv[1]):
        if not category:
            continue
        eligible = set(candidates(source, set(), category, max_len, words, min_len))
        collected = eligible & have
        rej = (eligible & rejected) - collected
        wait = (eligible & waiting) - collected - rej
        out.append({'category': category, 'entries': entries, 'eligible': len(eligible), 'collected': len(collected),
                    'rejected': len(rej), 'waiting': len(wait), 'left': len(eligible - collected - rej - wait)})
    return out
