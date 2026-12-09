# Puzzle generator: how it works and how to tune it

A practical guide to the 🎲 puzzle generator: the data it uses, the flow from button to puzzle, the everyday procedures, and every setting you can change.

For the design history and measurements, see [GENERATOR-PLAN.md](GENERATOR-PLAN.md). For the app itself, see [PLAN.md](PLAN.md).

## The flow at a glance

```
🎲 Generate Puzzle (app)
   │  POST /generate
   ▼
hint-server.py (local helper)
   1. Pattern   generator/pattern.py   black cells shaped like the newspaper's   (~35 ms)
   2. Fill      generator/fill.py      every row/column word from data/words.txt (~0.03 s)
   3. Clues     generator/clues.py     one `claude -p` call (+ retries)          (~30–40 s, $0.07–0.27)
   │  { definitions, solution, seed, cost_usd, seconds }
   ▼
app: definitions list + empty grid; solution kept for ✔ / 🔤 / 📖 / 👎
```

Everything except the clue call runs locally and costs nothing.

## 1. The word database

### What it is

`data/words.txt` has one word per line: `word<TAB>score<TAB>sources`.
- **word:** Hebrew letters only, with no final letter forms (שלום is written שלומ). Length 2–12.
- **score:** how common the word is, 0–100. It is `10 × log10(frequency count)` from the frequency list.
  - Scores run from about 21 to 67 in practice.
  - 0 means the word isn't in the frequency list at all.
- **sources:** `h` = Hspell, `k` = an answer from one of your solved puzzles.

**Tiers:**
- **Common tier:** words with score > 0, about 24,700 words. Generation uses only this tier.
- **Full tier:** every Hspell form, about 464,000 words. Not used, because the common tier always fills a grid.

The build also writes `data/known-clues.tsv` (answer<TAB>clue): the real clues from your solved puzzles, used as style examples for clue writing.

`data/` is **not in git**, because Hspell is GPL.

### How it is built: once, by hand

```bash
python3 tools/build-wordlist.py     # or: tools/build.sh   (about 2 seconds)
```

**The Hspell program is never run.** The script only reads Hspell's installed dictionary file and decodes it itself.

| Input | Provides |
|---|---|
| `/usr/share/hspell/hebrew.wgz`<br> (`sudo apt install hspell`) | all 469,509 inflected forms, without prefixes ו/ה/ב/ל/מ/ש/כ |
| `data/he_freq_50k.txt` | word frequencies (OpenSubtitles 2018, CC-BY-SA); the script prints the download command if it's missing |
| `~/Insync/Crosswords/*.json` | answers and clues from your solved puzzles |
| `tools/blocked-words`, `tools/unwanted-words` | words to leave out (see below) |

**Rebuild when:**
- you add solved puzzles (new known answers and clue examples);
- you change a scoring setting in the build script;
- you upgrade Hspell, or switch frequency lists.

After rebuilding, **restart the helper**, because it keeps the word list in memory.

**At run time,** the helper loads `words.txt` on the first 🎲 request (about 0.3 s) and keeps it. When loading, it also drops the words in both lists. So a list edit takes effect on a helper restart, even without a rebuild.

### Removing words

There are two lists, both in git (they're our own content, not Hspell's):

| File | For |
|---|---|
| `tools/blocked-words` | vulgar, sexual or offensive forms |
| `tools/unwanted-words` | valid forms that don't belong in a puzzle: odd, archaic, non-standard, too awkward |

Format of both files:
- One word per line, in its **exact form**. Other inflections aren't affected, so list each one. (This is on purpose: blocking parts of words would also remove innocent words like מזון or אחראי.)
- Final letters can be written either way (שלום or שלומ).
- `#` starts a comment: a whole line, or a note after the word (`המחישיני   # awkward`).
- A multi-word answer is written joined (שלוםעולם).
- The build warns about a line that isn't a single word, rather than ignoring it.

Ways to remove a word:

| Way | Takes effect |
|---|---|
| **👎** in a generated puzzle: the answer under the cursor → confirm | immediately: added to `unwanted-words` with a note (date, puzzle seed) and dropped from the helper's memory |
| Edit either list by hand | on the next helper restart (rebuild too, to update `words.txt` itself) |
| Delete the line from `words.txt` | on the next helper restart, but **undone by the next rebuild**; only for quick experiments |

To bring a word back, delete its line from the list, then rebuild or restart.

## 2. Pattern and fill

**Pattern** (`generator/pattern.py`):
- **Placement:** black cells are placed one at a time, only where the app's rules still hold:
  - no two black cells next to each other;
  - every letter belongs to a word.
- **Weighting:** cutting a long run is favored, and leaving a 2-letter piece is discouraged.
- **Acceptance:** a pattern is kept only if it fits limits measured on 31 newspaper puzzles (see the settings table).

**Fill** (`generator/fill.py`):
- **The search:** it always fills next the word place with the fewest candidates, and checks the crossing words ahead.
- **Candidates:** up to 30 per word place, most preferred first, with random noise so each puzzle is different.
- **Rules:** no word appears twice in a puzzle.
- **Giving up:** a stuck pattern is abandoned after 2 s and a new pattern is tried, up to 30 s in total.
- **Very frequent words** (את, לא, זה… score ≥ 55) are mostly function words, so they get an average word's priority instead of the top one.

A **seed** makes a puzzle reproducible: the same seed and the same word list give the same grid. The seed is saved in the puzzle file (`generated.seed`) and in 👎 notes.

## 3. The clues

**One Claude call per puzzle** (`claude -p`, model `opus`, no tools, no saved session, JSON reply). It receives:
- **System prompt** (`SYSTEM_PROMPT` in `generator/clues.py`, plain English), with the style rules:
  - short, Israel Hayom-style clues (1–4 words);
  - match the answer's grammatical form (person, gender, number, tense, attached pronouns);
  - for an unvowelled word, choose the meaning that makes the best clue; a function word may get another meaning (את → "כלי חפירה");
  - never use the answer, a word containing it, or its root;
  - tags such as (עגה) only when they help;
  - all clues different, and clean.
- **Style examples:** 40 real clues, chosen at random each time from `data/known-clues.tsv`, leaving out this puzzle's own answers.
- **The answers,** numbered, with the last letter in final form (שמ → שם). There is **no grid context**: Claude doesn't see crossing words.

**Checks in code** (`clue_problem`, plus a repeat check). A clue is rejected if it:
- is missing, or longer than 60 characters;
- contains `/` (the clue separator), or something the parser would read as a line label ("ב.", "3.");
- contains the answer, contains it inside a word (answers of 3+ letters), or has it with prefixes (ו/ה/ב/ל/מ/ש/כ);
- repeats another clue in the puzzle (ignoring spacing and punctuation).

**Retries:** rejected clues are asked again, only those answers, up to 2 more times. A clue still failing is kept, and logged in the helper's console.

**Output:** the clues are laid out as the newspaper's definitions text (`אופקי:` / `א. … / …`, `אנכי:` / `1. … / …`). The app parses it exactly like an OCR'd puzzle.

### Why some clues are confusing

- About 48 clues are written in one go, and **nothing checks that a clue leads to its answer.** The checks catch only leaks and formatting.
- **Unvowelled answers are ambiguous.** Claude sometimes clues a reading loosely, or mixes two readings (נרי → "הפתילייה שלי").
- **Matching the grammatical form makes inflected answers awkward** (ספריה = her books → "הכרכים שלה").
- **Many answers are inflected verb forms,** which are hard to clue naturally. That is partly a fill issue.

### Possible improvements (not built yet)

| Idea | Effect | Cost |
|---|---|---|
| **Blind-solve check:** a second call solves each clue without the answer; clues that don't lead back are rewritten | catches most confusing clues | about double: $0.15–0.50 per puzzle |
| **👎 for clues:** collect bad clues with a reason, and feed them to the prompt as "avoid" | the prompt learns your taste | free |
| **Prefer nouns in the fill,** using Hspell's part-of-speech data (`hebrew.wgz.desc`) | fewer awkward verb forms to clue | free |

The blind-solve check is the recommended first step.

## 4. Procedures

| Task | Steps |
|---|---|
| **First setup** (or a new computer) | `sudo apt install hspell` → download the frequency list (the build prints the command) → `tools/build.sh` → `./startHint.sh` |
| **Generate a puzzle** | `./startHint.sh` → open http://127.0.0.1:8765 → 🎲 צור תשבץ (about 30–60 s) → 💾 שמור to keep it, including its solution |
| **Check / reveal** | ✔ בדוק marks wrong cells in red · 🔤 גלה אות · 📖 גלה מילה (undoable) |
| **Drop a bad word** | cursor on it → 👎 → confirm |
| **Drop many words by hand** | edit `tools/unwanted-words` → restart the helper (optionally `tools/build.sh` first) |
| **Bring a word back** | delete its line from the list → restart the helper |
| **Add newly solved puzzles to the data** | save them in ~/Insync/Crosswords → `tools/build.sh` → restart the helper |
| **Try generation without the app** | `python3 -m generator.pattern [seed]` prints a pattern (free) · `python3 -m generator.fill [seed]` prints a filled grid (free) · `python3 -m generator.clues [seed]` writes real clues (costs one Claude call) and saves `data/samples/seed-<n>.json`, loadable with 📂 טען → ממיקום אחר |
| **Run the tests** | `python3 -m unittest discover -s tests` (no Claude calls; uses a fake) |
| **Keep your word choices** | commit `tools/unwanted-words` now and then; it's in git |

## 5. Settings

"Applies after" says what you need to do for a change to take effect.

### Word list (`tools/build-wordlist.py`), applies after a rebuild + helper restart

| Setting | Default | Effect |
|---|---|---|
| `KNOWN_SCORE` | 21 | Minimum score of answers from your solved puzzles. 21 is the bottom of the common tier: always allowed, never preferred. Raise it to reuse past answers more. |
| `MIN_LEN`, `MAX_LEN` | 2, 12 | Word lengths kept |
| `--hspell`, `--freq`, `--puzzles`, `--out`, `--blocklist` | see `--help` | Input and output paths; `--blocklist` may be repeated, and replaces the two default lists |

### Pattern (`generator/pattern.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `NEWSPAPER_LIMITS['black']` | 26–34 | Black cells per grid |
| `NEWSPAPER_LIMITS['words']` | 42–52 | Words per puzzle |
| `NEWSPAPER_LIMITS['words_per_line']` | 1–4 | Words in each row and column |
| `NEWSPAPER_LIMITS['black_per_line']` | 1–5 | Black cells in each row and column |
| `NEWSPAPER_LIMITS['two_letter']` | 0–10 | 2-letter words |
| `NEWSPAPER_LIMITS['long']` | 0–6 | Words of 7+ letters |
| `NEWSPAPER_LIMITS['max_len']` | 10 | Longest word |
| `_cut_weight`: `- 6`, `0.15` | | How strongly runs over 6 letters get cut, and how strongly 2-letter pieces are avoided |

### Fill (`generator/fill.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `WordList.load(min_score=…)` | 1 | 1 = common tier only; 0 = every Hspell form (more, but more obscure, words) |
| `TOP_SCORE`, `TOP_PRIORITY` | 55, 30 | Words with score ≥ 55 (mostly function words) are treated as priority 30. Raise `TOP_SCORE` to let them back in. |
| `fill(breadth=…)` | 30 | Candidates tried per word place. Higher = more thorough, slower on hard patterns. |
| `fill(noise=…)` | 15 | Random spread added to priorities. Higher = more variety, less common words. 0 = always the most common choice. |
| `fill(time_limit=…)` | 2 s | Time per pattern before trying a new one |
| `generate_filled(time_limit=…)` | 30 s | Total time before giving up |

### Clues (`generator/clues.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `SYSTEM_PROMPT` | | The style rules (plain English); the main lever for clue quality |
| `EXAMPLES` | 40 | Real clues shown as style examples (more = closer to the newspaper's style, a larger prompt) |
| `MAX_CLUE_LEN` | 60 | Longest clue accepted, in characters |
| `MAX_RETRIES` | 2 | Extra calls for rejected clues |
| `PREFIXES` | ו ה ב ל מ ש כ | Prefixes considered by the leak check |

### Helper (`hint-server.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `HINT_MODEL` (environment variable) | `opus` | Claude model for clues and hints, e.g. `HINT_MODEL=sonnet ./startHint.sh` (cheaper, faster, weaker) |
| `HINT_PORT` (environment variable) | 8765 | Helper port. The app always calls 8765; other ports are for testing. |
| `HINT_ORIGINS` (environment variable) | | Extra allowed page origins, comma-separated |
| `TIMEOUT_S` | 120 s | Time limit per Claude call |

## 6. Files

| File | Role | In git |
|---|---|---|
| `tools/build-wordlist.py`, `tools/build.sh` | build the word list | yes |
| `tools/blocked-words`, `tools/unwanted-words` | words left out | yes |
| `generator/pattern.py` | black-cell patterns | yes |
| `generator/fill.py` | word list index + grid filler | yes |
| `generator/clues.py` | clue prompt, checks, definitions text | yes |
| `generator/claude_cli.py` | runs `claude -p` (shared with hints) | yes |
| `generator/blocklists.py` | reads and appends the two lists | yes |
| `hint-server.py` | helper: `/hint`, `/generate`, `/unwanted`, and serves the app | yes |
| `tests/` | unit and endpoint tests (fake Claude) | yes |
| `data/words.txt`, `data/known-clues.tsv` | built word list and clue examples | **no** (GPL / local) |
| `data/he_freq_50k.txt` | downloaded frequency list | **no** |
| `data/samples/` | puzzles from `python3 -m generator.clues` | **no** |
