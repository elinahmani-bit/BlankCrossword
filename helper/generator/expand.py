"""Expanding the collection: more answers for clues that name a category.

A clue is worth expanding when it already has two or more answers (יסוד
כימי, עיר באיטליה), or starts with a category word (עיר, נהר, צייר, סוג…).
📚's "🧩 להרחבה" filter lists them, most answers first; 🔎 asks Claude for
more answers that fit (suggest), each checked against Hebrew Wikipedia
(articles), and the player ticks the ones to add. A clue marked done
(✔ סיימתי) is kept in data/expand-done.tsv: it stays in the list, after
the others, marked with the date (↩ unmarks it).
"""

import csv
import datetime
import json
import os
import threading
import urllib.parse
import urllib.request

from . import collection

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the repository (helper/generator/ is two levels down)
DONE = os.path.join(ROOT, 'data', 'expand-done.tsv')
USER_AGENT = 'BlankCrossword/1.0 (Hebrew crossword word list; python-urllib)'
MAX_SUGGESTIONS = 15

# The first word of a clue that names a category (extend as needed)
CATEGORY_WORDS = set('''
עיר נהר הר מדינה אי יסוד כלי צייר סופר סופרת משורר משוררת מלחין מדען זמר זמרת שחקן שחקנית
מין סוג עץ פרח צמח עוף ציפור דג יונק חרק נחש זוחל מחלה מטבע אות ספר אל אלה נביא שופט מלך מלכת
בירת ים אגם מאכל ירק פרי תבלין מינרל אבן מתכת גז יחידת חודש כוכב מזל שבט עם שפה ריקוד ספורט
כדורגלן קיבוץ מושב יישוב נחל צבע מכוכבי מספרי מגדולי
'''.split())

_lock = threading.Lock()


def clean(clue):
    return ' '.join(str(clue or '').split())


def is_category(clue):
    """The clue starts with a category word (עיר באיטליה, סוג של נחש)."""
    words = clean(clue).split()
    return bool(words) and words[0] in CATEGORY_WORDS


def read_done(path=None):
    """{clue: the date it was marked visited}"""
    path = path or DONE
    if not os.path.exists(path):
        return {}
    with open(path, encoding='utf-8', newline='') as f:
        return {clean(r[0]): (r[1] if len(r) > 1 else '') for r in csv.reader(f, delimiter='\t') if r and r[0] != 'clue'}


def set_done(clue, done=True, path=None):
    """Mark a clue visited (it moves to the end of the list), or not."""
    path = path or DONE
    clue = clean(clue)
    with _lock:
        rows = []
        if os.path.exists(path):
            with open(path, encoding='utf-8', newline='') as f:
                rows = [r for r in csv.reader(f, delimiter='\t') if r and r[0] != 'clue' and clean(r[0]) != clue]
        if done:
            rows.append([clue, datetime.date.today().isoformat()])
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f, delimiter='\t', lineterminator='\n')
            w.writerow(['clue', 'date'])
            w.writerows(rows)
        os.replace(tmp, path)


def answers_by_clue(rows):
    """{clue: [answers as written]}, one answer per grid form."""
    by = {}
    for r in rows:
        answers = by.setdefault(clean(r['clue']), [])
        if collection.grid_form(r['answer']) not in {collection.grid_form(a) for a in answers}:
            answers.append(r['answer'])
    return by


def expandable(rows, done_path=None):
    """The clues worth expanding: [{clue, answers, done}], most answers
    first; the visited ones (done: the date) after the rest."""
    done = read_done(done_path)
    out = [{'clue': clue, 'answers': answers, 'done': done.get(clue, '')}
           for clue, answers in answers_by_clue(rows).items() if len(answers) >= 2 or is_category(clue)]
    out.sort(key=lambda e: (bool(e['done']), -len(e['answers']), e['clue']))
    return out


SYSTEM_PROMPT = """You help expand a Hebrew crossword word list. Given a clue and the answers it already has, suggest MORE answers that fit the clue exactly, in the same sense as the existing answers.

Rules:
- Each answer must fit the clue fully and precisely (for "עיר באיטליה": an Italian city, not a region or a village).
- Only well-known answers that an educated Israeli solver would recognize; no obscure items.
- Write each answer in common modern Hebrew spelling, with its full name as Hebrew Wikipedia titles it (הר קניה, not קניה) (final letters, spaces between words; no niqqud, no parentheses).
- No answer already given, and none of the "already suggested" ones.
- 2 to 12 letters (not counting spaces).
- Most famous first. Up to 15 answers; fewer if the set is small or nearly complete (then say so in "note")."""

SCHEMA = {
    'type': 'object',
    'properties': {
        'answers': {'type': 'array', 'items': {'type': 'string'}},
        'note': {'type': 'string'},
    },
    'required': ['answers'],
}


def user_prompt(clue, existing, seen=()):
    text = f'Clue: "{clue}"\nAnswers it already has: {", ".join(existing) or "(none)"}'
    if seen:
        text += f'\nAlready suggested (don\'t repeat): {", ".join(seen)}'
    return text


def articles(titles, timeout=20):
    """{title: the Hebrew Wikipedia article's title (after redirects), or None}.
    Looked up at call time, so tests can replace it."""
    found = {t: None for t in titles}
    titles = list(titles)
    for start in range(0, len(titles), 50):
        batch = titles[start:start + 50]
        url = 'https://he.wikipedia.org/w/api.php?' + urllib.parse.urlencode({
            'action': 'query', 'titles': '|'.join(batch), 'redirects': 1, 'format': 'json', 'formatversion': 2})
        req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            query = json.load(resp).get('query', {})
        moved = {}
        for step in query.get('normalized', []) + query.get('redirects', []):
            moved[step['from']] = step['to']
        pages = {p['title']: p for p in query.get('pages', [])}
        for t in batch:
            final = t
            for _ in range(3):
                final = moved.get(final, final)
            page = pages.get(final)
            if page and not page.get('missing') and not page.get('invalid'):
                found[t] = final
    return found


def without_kind(answer, clue):
    """The answer without the kind the clue already names, as the collection
    writes it ("הר באפריקה": קניה, not הר קניה). Kept whole when the rest
    starts with ה (הר השולחן), as the Wikidata download does."""
    kind = clean(clue).split(' ', 1)[0]
    rest = answer[len(kind) + 1:] if answer.startswith(kind + ' ') else ''
    return rest if rest and not rest.startswith('ה') else answer


def suggest(clue, rows, run, seen=()):
    """More answers for the clue: ([{answer, length, article, clues}], note,
    cost). run(system, user, schema) → (data, cost) is the Claude call.
    article: the Hebrew Wikipedia title, or '' when there's none (doubtful);
    clues: the answer's other clues already in the collection."""
    clue = clean(clue)
    existing = answers_by_clue(rows).get(clue, [])
    have = {collection.grid_form(a) for a in existing}
    data, cost = run(SYSTEM_PROMPT, user_prompt(clue, existing, seen), SCHEMA)
    picked, titles, grids = [], {}, set()
    for raw in data.get('answers', []):
        full = collection.written_form(str(raw))
        answer = collection.written_form(without_kind(full, clue))
        grid = collection.grid_form(answer)
        if not answer or grid in have or grid in grids or not 2 <= len(grid) <= 12:
            continue
        grids.add(grid)
        picked.append(answer)
        titles[answer] = full                      # the Wikipedia check uses the full name
    picked = picked[:MAX_SUGGESTIONS]
    try:
        found = articles([titles[a] for a in picked]) if picked else {}
    except Exception:            # no network: nothing marked as found
        found = {}
    found = {a: found.get(titles[a]) for a in picked}
    other = {}
    for r in rows:
        other.setdefault(collection.grid_form(r['answer']), []).append(r['clue'])
    out = [{'answer': a, 'length': len(collection.grid_form(a)), 'article': found.get(a) or '',
            'clues': other.get(collection.grid_form(a), [])[:3]} for a in picked]
    return out, str(data.get('note', ''))[:300], cost
