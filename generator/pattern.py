"""Black-cell patterns for generated puzzles.

A pattern is a tuple of rows; each row is a tuple of booleans (True = black).
Row 0 is the top row (א) and column 0 the rightmost column (1), as in the app.

Rules (the same ones the app checks in lineProblem):
  - no two black cells are next to each other, horizontally or vertically;
  - every letter has a letter next to it in its row or its column, so it
    belongs to at least one word.
A word ("slot") is a run of 2+ letters between black cells or the border.

On top of the rules, generate() only returns patterns whose shape is within
the limits measured on the newspaper's puzzles (NEWSPAPER_LIMITS).
"""

from dataclasses import dataclass
import random

SIZE = 12

# Measured on 31 completed newspaper puzzles (see docs/GENERATOR-PLAN.md)
NEWSPAPER_LIMITS = {
    'black': (26, 34),           # black cells in the grid
    'words': (42, 54),           # words in the puzzle (54: 2025-02-07)
    'words_per_line': (1, 4),    # words in each row and column
    'black_per_line': (1, 5),    # black cells in each row and column
    'two_letter': (0, 10),       # 2-letter words
    'long': (0, 6),              # words of 7+ letters
    'max_len': 10,               # longest word
    # Words with fewer than half their letters crossed by another word: such
    # a word is hard to pin down (ג?ז or ר?פ with only the middle א crossed).
    # The newspaper has 4 in 2,340 words (5-letter words with 2 crossed).
    'undercrossed': (0, 0),
}


@dataclass(frozen=True)
class Slot:
    kind: str        # 'row' or 'col'
    line: int        # row or column index
    start: int       # index of the first cell along the line
    length: int
    cells: tuple     # ((row, col), ...) in reading order: right to left / top to bottom


def line_runs(line):
    """(start, length) of each run of letters in a sequence of booleans (True = black)."""
    runs, start = [], None
    for i, black in enumerate(list(line) + [True]):
        if not black and start is None:
            start = i
        elif black and start is not None:
            runs.append((start, i - start))
            start = None
    return runs


def slots(pattern):
    size = len(pattern)
    result = []
    for r in range(size):
        for start, length in line_runs(pattern[r]):
            if length >= 2:
                result.append(Slot('row', r, start, length, tuple((r, start + i) for i in range(length))))
    for c in range(size):
        column = [pattern[r][c] for r in range(size)]
        for start, length in line_runs(column):
            if length >= 2:
                result.append(Slot('col', c, start, length, tuple((start + i, c) for i in range(length))))
    return result


def _is_black(pattern, r, c):
    """Black or outside the grid."""
    size = len(pattern)
    return not (0 <= r < size and 0 <= c < size) or pattern[r][c]


def _neighbors(r, c):
    return ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))


def rule_problems(pattern):
    """List of rule violations, empty when the pattern is valid."""
    size = len(pattern)
    problems = []
    for r in range(size):
        for c in range(size):
            if pattern[r][c]:
                if c + 1 < size and pattern[r][c + 1]:
                    problems.append(f'adjacent black cells at ({r},{c})-({r},{c + 1})')
                if r + 1 < size and pattern[r + 1][c]:
                    problems.append(f'adjacent black cells at ({r},{c})-({r + 1},{c})')
            elif all(_is_black(pattern, y, x) for y, x in _neighbors(r, c)):
                problems.append(f'letter at ({r},{c}) belongs to no word')
    return problems


def stats(pattern):
    size = len(pattern)
    lines = [list(pattern[r]) for r in range(size)] + [[pattern[r][c] for r in range(size)] for c in range(size)]
    lengths = [s.length for s in slots(pattern)]
    words_per_line = [sum(1 for _, n in line_runs(line) if n >= 2) for line in lines]
    black_per_line = [sum(line) for line in lines]
    crossed = _crossed_cells(pattern)
    return {
        'black': sum(black_per_line[:size]),
        'words': len(lengths),
        'words_per_line': (min(words_per_line), max(words_per_line)),
        'black_per_line': (min(black_per_line), max(black_per_line)),
        'two_letter': lengths.count(2),
        'long': sum(1 for n in lengths if n >= 7),
        'max_len': max(lengths, default=0),
        'lengths': sorted(lengths),
        'undercrossed': sum(1 for s in slots(pattern) if 2 * sum(c in crossed for c in s.cells) < s.length),
    }


def _crossed_cells(pattern):
    """Cells in two words (a row word and a column word)."""
    seen, crossed = set(), set()
    for s in slots(pattern):
        for cell in s.cells:
            (crossed if cell in seen else seen).add(cell)
    return crossed


def limit_problems(pattern, limits=NEWSPAPER_LIMITS):
    """List of ways the pattern's shape is outside the limits, empty when it fits."""
    s = stats(pattern)
    problems = []
    for key in ('black', 'words', 'two_letter', 'long', 'undercrossed'):
        low, high = limits[key]
        if not low <= s[key] <= high:
            problems.append(f'{key} {s[key]} not in {low}-{high}')
    for key in ('words_per_line', 'black_per_line'):
        low, high = limits[key]
        if s[key][0] < low or s[key][1] > high:
            problems.append(f'{key} {s[key][0]}-{s[key][1]} not within {low}-{high}')
    if s['max_len'] > limits['max_len']:
        problems.append(f"max_len {s['max_len']} > {limits['max_len']}")
    return problems


def _can_blacken(grid, r, c):
    """Can (r, c) turn black without breaking a rule?"""
    if grid[r][c] or any(_is_black(grid, y, x) and 0 <= y < len(grid) and 0 <= x < len(grid)
                         for y, x in _neighbors(r, c)):
        return False
    grid[r][c] = True
    boxed = any(0 <= y < len(grid) and 0 <= x < len(grid) and not grid[y][x]
                and all(_is_black(grid, yy, xx) for yy, xx in _neighbors(y, x))
                for y, x in _neighbors(r, c))
    grid[r][c] = False
    return not boxed


def _random_pattern(rng, size, target):
    """Add black cells one at a time at random allowed places until `target`
    are placed. Places are weighted by _cut_weight, so long runs get cut and
    2-letter pieces stay rare. Returns None if no allowed place is left first."""
    grid = [[False] * size for _ in range(size)]
    for _ in range(target):
        candidates, weights = [], []
        for r in range(size):
            for c in range(size):
                if _can_blacken(grid, r, c):
                    candidates.append((r, c))
                    weights.append(_cut_weight(grid, r, c, 0, 1) * _cut_weight(grid, r, c, 1, 0))
        if not candidates:
            return None
        r, c = rng.choices(candidates, weights=weights)[0]
        grid[r][c] = True
    return tuple(tuple(row) for row in grid)


def _cut_weight(grid, r, c, dr, dc):
    """How welcome a black cell at (r, c) is for its run of letters in
    direction (dr, dc): the run splits into a piece before and after it."""
    before, after = _letters_from(grid, r, c, -dr, -dc), _letters_from(grid, r, c, dr, dc)
    weight = 1.0 + max(0, before + after + 1 - 6)   # cutting a long run is welcome
    for piece in (before, after):
        if piece == 2:
            weight *= 0.15                          # a new 2-letter word
    return weight


def _letters_from(grid, r, c, dr, dc):
    """Letters in a row from (r, c), not counting it, in direction (dr, dc)."""
    size, n = len(grid), 0
    y, x = r + dr, c + dc
    while 0 <= y < size and 0 <= x < size and not grid[y][x]:
        n += 1
        y, x = y + dr, x + dc
    return n


def generate(rng=None, size=SIZE, limits=NEWSPAPER_LIMITS, max_tries=2000):
    """A random valid pattern within the limits. Raises RuntimeError if none
    is found in max_tries attempts."""
    rng = rng or random.Random()
    low, high = limits['black']
    for _ in range(max_tries):
        pattern = _random_pattern(rng, size, rng.randint(low, high))
        if pattern and not rule_problems(pattern) and not limit_problems(pattern, limits):
            return pattern
    raise RuntimeError(f'no pattern within the limits after {max_tries} tries')


def to_strings(pattern):
    """Rows as strings in the app's file order (column 1 first): '.' black, '_' letter."""
    return [''.join('.' if b else '_' for b in row) for row in pattern]


def from_strings(rows):
    return tuple(tuple(ch == '.' for ch in row) for row in rows)


if __name__ == '__main__':
    import sys
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else None
    p = generate(random.Random(seed))
    s = stats(p)
    for row in to_strings(p):
        print(' '.join('■' if ch == '.' else '·' for ch in reversed(row)))  # shown right to left
    print({k: v for k, v in s.items() if k != 'lengths'})
