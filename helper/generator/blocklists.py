"""Lists of words left out of generated puzzles.

  tools/blocked-words   vulgar, sexual or offensive forms
  tools/unwanted-words  valid forms that don't belong in a puzzle (odd,
                        archaic, non-standard); the app's 👎 button adds here

Format: one word per line, exact form (final letters either way); "#" starts
a comment, as a whole line or a note after the word. The helper drops
these words from the collection's answers when it loads them (at start, and
whenever data/collection.tsv is rebuilt); 👎 also removes the word at once.
"""

import os
import re
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the repository (helper/generator/ is two levels down)
BLOCKED = os.path.join(ROOT, 'tools', 'blocked-words')
UNWANTED = os.path.join(ROOT, 'tools', 'unwanted-words')
FINALS = str.maketrans('םןץףך', 'מנצפכ')
HEBREW_WORD = re.compile(r'^[א-ת]{2,12}$')

_lock = threading.Lock()


def paths():
    """The lists, looked up at call time (tests point UNWANTED elsewhere)."""
    return [BLOCKED, UNWANTED]


def normalize(word):
    """The word with regular letters instead of finals, or None if it isn't a plain 2-12 letter Hebrew word."""
    word = str(word).strip().translate(FINALS)
    return word if HEBREW_WORD.match(word) else None


def read(path):
    """(words, problems): the words in a list file, and (line number, text) of lines that aren't a word."""
    words, problems = set(), []
    if not os.path.exists(path):
        return words, problems
    with open(path, encoding='utf-8') as f:
        for number, line in enumerate(f, 1):
            text = line.split('#', 1)[0].strip()
            if not text:
                continue
            word = normalize(text)
            if word:
                words.add(word)
            else:
                problems.append((number, text))
    return words, problems


def read_all():
    words = set()
    for path in paths():
        words |= read(path)[0]
    return words


def append(word, note='', path=None):
    """Add a word to a list (default: unwanted-words). Returns False if it was already listed."""
    word = normalize(word)
    if not word:
        raise ValueError('not a word')
    path = path or UNWANTED
    with _lock:
        if word in read(path)[0]:
            return False
        needs_newline = os.path.exists(path) and os.path.getsize(path) > 0
        if needs_newline:
            with open(path, 'rb') as f:
                f.seek(-1, os.SEEK_END)
                needs_newline = f.read(1) != b'\n'
        with open(path, 'a', encoding='utf-8') as f:
            if needs_newline:
                f.write('\n')
            f.write(word + (f'   # {note}' if note else '') + '\n')
    return True


def remove(word, path=None):
    """Take a word off a list (default: unwanted-words), keeping every other line
    and comment. Returns False if it wasn't listed."""
    word = normalize(word)
    path = path or UNWANTED
    if not word or not os.path.exists(path):
        return False
    with _lock:
        with open(path, encoding='utf-8') as f:
            lines = f.readlines()
        kept = [line for line in lines if normalize(line.split('#', 1)[0]) != word]
        if len(kept) == len(lines):
            return False
        with open(path, 'w', encoding='utf-8') as f:
            f.writelines(kept)
    return True
