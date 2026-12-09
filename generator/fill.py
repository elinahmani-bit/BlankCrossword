"""Fill a black-cell pattern with Hebrew words.

Every slot (run of 2+ letters, see pattern.slots) must become a word from the
word list, crossing slots must agree on their shared letters, and no word may
appear twice in a puzzle.

The search:
  - Index: for each word length, the words sorted by score (most common
    first), and for each (position, letter) a bitset (Python int) of the words
    with that letter there. A slot's candidates are the AND of the bitsets of
    its letters that are already set.
  - Order: always fill next the open slot with the fewest candidates.
  - Values: the most common candidates first, with a little random noise so
    each run gives a different puzzle; at most `breadth` candidates per slot.
  - Forward checking: a candidate is rejected at once if it leaves a crossing
    slot with no candidates, or completes a crossing slot with a used word.
  - The search gives up after `time_limit` seconds (default 2: a fill
    usually takes well under a second, so a stuck pattern is replaced fast); the caller then tries a
    new pattern (see generate_filled).
"""

import os
import random
import time

from . import pattern as P

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORDS_PATH = os.path.join(ROOT, 'data', 'words.txt')

# The most frequent words (score >= TOP_SCORE: את, לא, אני, זה, ...) are mostly
# function words, which make weak answers. They stay allowed, but get the
# priority of an average word instead of the highest one.
TOP_SCORE, TOP_PRIORITY = 55, 30


def priority(score):
    """How strongly the filler prefers a word with this frequency score."""
    return TOP_PRIORITY if score >= TOP_SCORE else score


class WordList:
    """Words grouped by length, with bitset indexes by (position, letter).
    Within a length, words are ordered by priority (preferred first)."""

    def __init__(self, entries, priority=priority):
        """entries: iterable of (word, score); words use regular (non-final) letters."""
        by_len = {}
        for word, score in entries:
            by_len.setdefault(len(word), []).append((word, priority(score)))
        self.words, self.priorities, self.index, self.all = {}, {}, {}, {}
        for n, items in by_len.items():
            items.sort(key=lambda ws: (-ws[1], ws[0]))
            self.words[n] = [w for w, _ in items]
            self.priorities[n] = [p for _, p in items]
            self.index[n] = self._build_index(self.words[n], n)
            self.all[n] = (1 << len(items)) - 1
        self.position = {w: (len(w), i) for n, ws in self.words.items() for i, w in enumerate(ws)}

    @staticmethod
    def _build_index(words, n):
        nbytes = (len(words) + 7) // 8
        arrays = [{} for _ in range(n)]
        for i, word in enumerate(words):
            byte, bit = i >> 3, 1 << (i & 7)
            for pos, letter in enumerate(word):
                arr = arrays[pos].get(letter)
                if arr is None:
                    arr = arrays[pos][letter] = bytearray(nbytes)
                arr[byte] |= bit
        return [{letter: int.from_bytes(arr, 'little') for letter, arr in pos_map.items()} for pos_map in arrays]

    @classmethod
    def load(cls, path=WORDS_PATH, min_score=1, extra=()):
        """Words with score >= min_score from words.txt (word<TAB>score<TAB>sources), plus extra
        (word, score) pairs. The default, 1, is the common tier; 0 loads every Hspell form."""
        entries = {}
        with open(path, encoding='utf-8') as f:
            for line in f:
                parts = line.rstrip('\n').split('\t')
                if len(parts) >= 2 and int(parts[1]) >= min_score:
                    entries[parts[0]] = int(parts[1])
        for word, score in extra:
            entries[word] = max(score, entries.get(word, score))
        return cls(entries.items())

    def __contains__(self, word):
        return word in self.position

    def remove(self, word):
        """Leave a word out of all later searches. Returns False if it wasn't in the list."""
        if word not in self.position:
            return False
        n, i = self.position.pop(word)
        self.all[n] &= ~(1 << i)
        return True

    def candidates(self, length, letters):
        """Bitset of words of this length matching letters (a sequence with None for open cells)."""
        mask = self.all.get(length, 0)
        index = self.index.get(length)
        for pos, letter in enumerate(letters):
            if letter is not None and mask:
                mask &= index[pos].get(letter, 0)
        return mask

    def word(self, length, i):
        return self.words[length][i]

    def priority(self, length, i):
        return self.priorities[length][i]


def _first_bits(mask, limit):
    """Indexes of the lowest set bits (= the most common words), at most limit."""
    found = []
    while mask and len(found) < limit:
        low = mask & -mask
        found.append(low.bit_length() - 1)
        mask ^= low
    return found


class _Search:
    def __init__(self, pattern, words, rng, time_limit, breadth, noise):
        self.words, self.rng, self.breadth, self.noise = words, rng, breadth, noise
        self.deadline = time.monotonic() + time_limit
        self.slots = P.slots(pattern)
        size = len(pattern)
        self.grid = [[None] * size for _ in range(size)]
        self.crossing = {}   # slot index -> indexes of slots sharing a cell
        by_cell = {}
        for k, slot in enumerate(self.slots):
            for cell in slot.cells:
                by_cell.setdefault(cell, []).append(k)
        for k, slot in enumerate(self.slots):
            self.crossing[k] = sorted({j for cell in slot.cells for j in by_cell[cell] if j != k})
        self.assigned = {}   # slot index -> word
        self.used = set()
        self.nodes = 0

    def letters(self, k):
        return [self.grid[r][c] for r, c in self.slots[k].cells]

    def domain(self, k):
        slot = self.slots[k]
        return self.words.candidates(slot.length, self.letters(k))

    def place(self, k, word):
        """Write the word; return the cells that were empty before."""
        written = []
        for (r, c), letter in zip(self.slots[k].cells, word):
            if self.grid[r][c] is None:
                self.grid[r][c] = letter
                written.append((r, c))
        self.assigned[k] = word
        self.used.add(word)
        return written

    def remove(self, k, written):
        for r, c in written:
            self.grid[r][c] = None
        self.used.discard(self.assigned.pop(k))

    def crossings_ok(self, k, word):
        """After placing word in slot k: every open crossing slot still has a
        candidate, and a crossing slot that is now complete is an unused word."""
        for j in self.crossing[k]:
            if j in self.assigned:
                continue
            letters = self.letters(j)
            if None in letters:
                if not self.domain(j):
                    return False
            else:
                done = ''.join(letters)
                if done not in self.words or done in self.used:
                    return False
        return True

    def ordered_candidates(self, k, mask):
        n = self.slots[k].length
        picks = _first_bits(mask, self.breadth)
        keyed = [(-(self.words.priority(n, i) + self.rng.gauss(0, self.noise)), i) for i in picks]
        return [self.words.word(n, i) for _, i in sorted(keyed)]

    def run(self):
        if time.monotonic() > self.deadline:
            raise TimeoutError
        self.nodes += 1
        # Most constrained open slot
        best, best_mask, best_count = None, 0, None
        for k in range(len(self.slots)):
            if k in self.assigned:
                continue
            mask = self.domain(k)
            count = mask.bit_count()
            if count == 0:
                return False
            if best is None or count < best_count:
                best, best_mask, best_count = k, mask, count
                if count == 1:
                    break
        if best is None:
            return True
        for word in self.ordered_candidates(best, best_mask):
            if word in self.used:
                continue
            written = self.place(best, word)
            if self.crossings_ok(best, word) and self.run():
                return True
            self.remove(best, written)
        return False


def fill(pattern, words, rng=None, time_limit=2.0, breadth=30, noise=15.0):
    """A dict {Slot: word} filling every slot of the pattern, or None if none
    was found within time_limit seconds."""
    search = _Search(pattern, words, rng or random.Random(), time_limit, breadth, noise)
    try:
        ok = search.run()
    except TimeoutError:
        ok = False
    except RecursionError:
        ok = False
    if not ok:
        return None
    return {search.slots[k]: w for k, w in search.assigned.items()}


def solution_rows(pattern, filled):
    """The filled grid as the app's row strings (column 1 first), '.' for black."""
    size = len(pattern)
    rows = [['.' if pattern[r][c] else None for c in range(size)] for r in range(size)]
    for slot, word in filled.items():
        for (r, c), letter in zip(slot.cells, word):
            rows[r][c] = letter
    return [''.join(row) for row in rows]


def generate_filled(words, rng=None, time_limit=30.0, per_pattern=2.0, **options):
    """(pattern, filled, tries): a new pattern and its fill, trying new patterns
    until one fills. Raises RuntimeError after time_limit seconds."""
    rng = rng or random.Random()
    deadline = time.monotonic() + time_limit
    tries = 0
    while time.monotonic() < deadline:
        tries += 1
        pat = P.generate(rng)
        left = deadline - time.monotonic()
        filled = fill(pat, words, rng, time_limit=min(per_pattern, max(left, 0.1)), **options)
        if filled is not None:
            return pat, filled, tries
    raise RuntimeError(f'no filled puzzle within {time_limit} s ({tries} patterns tried)')


if __name__ == '__main__':
    import sys
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else None
    min_score = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    t0 = time.monotonic()
    wl = WordList.load(min_score=min_score)
    t1 = time.monotonic()
    pat, filled, tries = generate_filled(wl, random.Random(seed))
    t2 = time.monotonic()
    for row in solution_rows(pat, filled):
        print(' '.join('■' if ch == '.' else ch for ch in reversed(row)))
    print(f'load {t1 - t0:.1f} s, fill {t2 - t1:.1f} s, patterns tried {tries}')
