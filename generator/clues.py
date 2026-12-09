"""Clues for a filled puzzle, written by Claude, and the definitions text.

One `claude -p` call writes a clue for every answer. Each clue is checked:
  - every answer got exactly one non-empty clue;
  - the clue doesn't give the answer away: no word of the clue is the answer,
    contains it (answers of 3+ letters), or is the answer with a prefix
    (ו/ה/ב/ל/מ/ש/כ);
  - it differs from every other clue in the puzzle;
  - it is short, has no "/" (which separates clues in the definitions text)
    and nothing the parser could take for a line label ("ב." or "3.").
Answers whose clue fails get a second, smaller call (up to MAX_RETRIES).

definitions_text() lays the clues out like the newspaper, so the app's parser
(definitions.js) reads them unchanged:
    אופקי:
    א. clue / clue
    ...
    אנכי:
    1. clue / clue
"""

import os
import random
import re

from .claude_cli import run_claude

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWN_CLUES = os.path.join(ROOT, 'data', 'known-clues.tsv')
ROW_LABELS = 'אבגדהוזחטיכל'
PREFIXES = 'והבלמשכ'
FINAL_OF = dict(zip('מנצפכ', 'םןץףך'))
TO_REGULAR = str.maketrans('םןץףך', 'מנצפכ')
MAX_CLUE_LEN = 60
LABEL_LIKE = re.compile(r'(^|[\s,(])([א-ת]|\d{1,2})\s?\.')
MAX_RETRIES = 2
EXAMPLES = 40

SYSTEM_PROMPT = """You write clues (הגדרות) for a Hebrew blank crossword (תשבץ ריק), in the style of the Israel Hayom crossword.

You get a numbered list of answers. Write one clue for each answer.

Style:
- Short: usually 1-4 words, at most about 8. No full sentences, no final period.
- A clue is a definition, synonym, category or well-known fact that leads to the answer, like the examples below.
- Match the answer's grammatical form exactly: person, gender, number, tense and attached pronouns. For example, for תחליטו write a clue that is also second person plural future (e.g. "תכריעו"), for ספריה (her books) write "הכרכים שלה".
- A Hebrew word without vowels can have several meanings; pick the one that makes the best clue. For a function word, a different meaning is welcome (את: "כלי חפירה").
- Never use the answer itself, a word containing it, or a word from the same root in the clue.
- Answers are written without final letter forms; read them as normal Hebrew words.
- Add a short tag in parentheses only when it helps: (עגה), (ר"ת), (בהשאלה), (מקראי).
- Don't use "/" in a clue.
- Every clue in the puzzle must be different; vary them, and don't start many of them the same way.
- Keep clues clean, as in a family newspaper: for a word that also has a vulgar meaning, use another meaning.

Examples of real clues from the newspaper (answer: clue):
{examples}

Reply with every answer's number and its clue."""

SCHEMA = {
    'type': 'object',
    'additionalProperties': False,
    'required': ['clues'],
    'properties': {
        'clues': {
            'type': 'array',
            'items': {
                'type': 'object',
                'additionalProperties': False,
                'required': ['id', 'clue'],
                'properties': {'id': {'type': 'integer'}, 'clue': {'type': 'string'}},
            },
        },
    },
}


def with_final(word):
    """The answer as normally written: a final form for its last letter."""
    return word[:-1] + FINAL_OF.get(word[-1], word[-1]) if word else word


def line_label(slot):
    return ROW_LABELS[slot.line] if slot.kind == 'row' else str(slot.line + 1)


def ordered_slots(filled):
    """Rows (א-ל) then columns (1-12); within a line, in reading order."""
    return sorted(filled, key=lambda s: (s.kind != 'row', s.line, s.start))


def load_examples(path=KNOWN_CLUES, rng=None, count=EXAMPLES, exclude=()):
    """A random sample of (answer, clue) pairs from solved puzzles, for the prompt."""
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        pairs = [tuple(line.rstrip('\n').split('\t', 1)) for line in f if '\t' in line]
    pairs = [(a, c) for a, c in pairs if a not in exclude and '/' not in c]
    return (rng or random.Random()).sample(pairs, min(count, len(pairs)))


def system_prompt(examples):
    lines = '\n'.join(f'{with_final(a)}: {c}' for a, c in examples)
    return SYSTEM_PROMPT.replace('{examples}', lines)


def user_prompt(items):
    """items: [(id, answer)]."""
    return 'Answers:\n' + '\n'.join(f'{i}. {with_final(answer)}' for i, answer in items)


def _letters(text):
    return ''.join(ch for ch in text.translate(TO_REGULAR) if 'א' <= ch <= 'ת')


def clue_problem(answer, clue):
    """Why a clue is not acceptable for this answer, or '' if it is."""
    if not clue.strip():
        return 'empty'
    if len(clue) > MAX_CLUE_LEN:
        return 'too long'
    if '/' in clue:
        return 'contains /'
    if LABEL_LIKE.search(clue):
        return 'looks like a line label'
    for token in re.split(r'[\s\-־,;:.()"\'״׳]+', clue):
        word = _letters(token)
        if not word:
            continue
        if word == answer or (len(answer) >= 3 and answer in word):
            return f'contains the answer ({token})'
        for n in (1, 2, 3):
            if len(word) > n and all(ch in PREFIXES for ch in word[:n]) and word[n:] == answer:
                return f'contains the answer with a prefix ({token})'
    return ''


def _same(clue):
    """Clues that differ only in spacing, punctuation or final letter forms
    count as the same (digits and Latin letters do count: "Zn", "מספר 3")."""
    return re.sub(r'[\W_]+', '', clue.translate(TO_REGULAR)).casefold()


def clean_clue(clue):
    return ' '.join(clue.split()).rstrip('.').strip()


def write_clues(filled, rng=None, run=run_claude, log=None):
    """{slot: clue} for every slot of a filled puzzle, and the total cost in USD.
    `run(system, user, schema) -> (data, cost)` is the Claude call (replaceable in tests).
    A clue still failing after MAX_RETRIES is kept, and reported through `log`."""
    rng = rng or random.Random()
    slots = ordered_slots(filled)
    answers = {i + 1: filled[s] for i, s in enumerate(slots)}
    system = system_prompt(load_examples(rng=rng, exclude=set(answers.values())))
    clues, problems, cost = {}, {}, 0.0
    pending = list(answers)
    for attempt in range(1 + MAX_RETRIES):
        if not pending:
            break
        user = user_prompt([(i, answers[i]) for i in pending])
        if attempt:
            user += ('\n\nThese answers were asked before, and the clues were rejected '
                     '(they gave the answer away, repeated another clue in the puzzle, were too long '
                     'or were missing). Write new clues.')
        data, call_cost = run(system, user, SCHEMA)
        cost += call_cost or 0
        got = {}
        for item in data.get('clues', []):
            try:
                i, clue = int(item['id']), clean_clue(str(item['clue']))
            except (KeyError, TypeError, ValueError):
                continue
            if i in answers and i not in got:
                got[i] = clue
        # Clues already accepted, so a new one can't repeat them
        taken = {_same(clues[j]): j for j in sorted(clues) if j not in pending}
        next_pending = []
        for i in pending:
            clue = got.get(i, '')
            problem = clue_problem(answers[i], clue)
            if not problem and taken.get(_same(clue), i) != i:
                problem = 'same clue as another answer'
            if not problem:
                taken[_same(clue)] = i
            if clue and (not problem or i not in clues):
                clues[i] = clue          # keep the best so far
            if problem:
                problems[i] = problem
                next_pending.append(i)
            else:
                problems.pop(i, None)
        pending = next_pending
    if log:
        for i, problem in problems.items():
            log(f'clue for {with_final(answers[i])} still rejected: {problem} ({clues.get(i, "")!r})')
    return {s: clues.get(i + 1, '') for i, s in enumerate(slots)}, cost


def definitions_text(clues):
    """The definitions text for {slot: clue}, in the newspaper's layout."""
    lines = {'row': {}, 'col': {}}
    for slot in ordered_slots(clues):
        lines[slot.kind].setdefault(slot.line, []).append(clues[slot] or '?')
    out = ['אופקי:']
    out += [f'{ROW_LABELS[r]}. ' + ' / '.join(lines['row'][r]) for r in sorted(lines['row'])]
    out += ['', 'אנכי:']
    out += [f'{c + 1}. ' + ' / '.join(lines['col'][c]) for c in sorted(lines['col'])]
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    # python3 -m generator.clues [seed]: generate a puzzle, write its clues
    # (one real Claude call, plus retries), print it and save it to data/samples/.
    import json
    import sys
    import time
    from . import fill as F

    seed = int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(10 ** 6)
    rng = random.Random(seed)
    pat, filled, _ = F.generate_filled(F.WordList.load(), rng)
    start = time.monotonic()
    clues, cost = write_clues(filled, rng, log=lambda m: print(m, file=sys.stderr))
    took = time.monotonic() - start
    for s in ordered_slots(clues):
        problem = clue_problem(filled[s], clues[s])
        print(f'{line_label(s):>2} {with_final(filled[s]):12} {clues[s]}' + (f'   ⚠ {problem}' if problem else ''))
    print(f'\nseed {seed}: {len(clues)} clues, {took:.0f} s, ${cost:.3f}')
    os.makedirs(os.path.join(ROOT, 'data', 'samples'), exist_ok=True)
    path = os.path.join(ROOT, 'data', 'samples', f'seed-{seed}.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'version': 2, 'grid': [''.join('.' if b else '_' for b in row) for row in pat],
                   'solution': F.solution_rows(pat, filled),
                   'definitions': definitions_text(clues), 'generated': {'seed': seed}},
                  f, ensure_ascii=False, indent=2)
    print(f'saved {path}')
