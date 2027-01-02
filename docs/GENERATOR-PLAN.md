# Plan: generating new puzzles (🎲 צור תשבץ)

> **Superseded (2026-12-13):** the Hspell word list and the Claude-written clues described below were removed. Hspell gave too many words that don't suit a crossword, and the AI clues were often badly phrased. Puzzles are now built only from the collection of solved puzzles (answers with their real clues); see [GENERATOR-GUIDE.md](GENERATOR-GUIDE.md). The pattern step (2) and the app integration (5, 6) still apply as described.

> For day-to-day use (procedures and every setting), see [GENERATOR-GUIDE.md](GENERATOR-GUIDE.md).

The app designs a complete blank crossword by itself and then lets you solve it in the normal grid:

1. It builds a 12×12 grid in memory.
2. It chooses the black cells.
3. It fills every row and column so that each one reads as real Hebrew words.
4. It writes the clues.
5. It loads the puzzle into the app with an empty grid for you to solve.

**Decisions so far**
- Generation runs only on this computer, in the hint helper (`hint-server.py`). The GitHub Pages site can still solve generated puzzles that were saved to a file, but it can't create new ones.
- The word list is built from **Hspell**. Hspell is GPL-licensed, so the list stays on this computer and is never committed to the repository or published.

## Target shape (measured on 31 completed puzzles in ~/Insync/Crosswords)

| Property | Newspaper puzzles |
|---|---|
| Grid | 12×12 |
| Black cells | 26–34 (average about 30) |
| Words per puzzle | about 48 |
| Word lengths | 2: 128 · 3: 440 · 4: 315 · 5: 350 · 6: 193 · 7: 46 · 8: 16 · 9: 4 · 10: 2 |

A generated puzzle follows the same rules the app already checks (`lineProblem`):

- No two black cells are next to each other (horizontally or vertically).
- No letter is boxed in by black cells.
- Every word is at least 2 letters.
- Answers use no final letter forms (ם ן ץ ף ך are written as מ נ צ פ כ).
- No answer appears twice in the same puzzle.

## Pipeline

### 1. Word list (`tools/build-wordlist.py` → `data/words.txt`, git-ignored)

- Install Hspell (`sudo apt install hspell`, version 1.4) and expand its compressed dictionary into all inflected forms (בית, הבית, בבית, לבית…). The exact extraction method still needs to be checked: Hspell's own tools or its data files.
- Normalize every form:
  - remove niqqud and geresh/gershayim;
  - convert final letters to regular letters;
  - keep only forms that are 2–12 letters long.
- **Commonness score** for each word, so the generator prefers familiar words:
  - Hebrew word-frequency data (for example a Hebrew Wikipedia frequency list), downloaded once and kept local.
  - The ~1,500 answers from the solved puzzles count as "known good" words and get a bonus.
- Two difficulty tiers:
  - *common* — the top N words by score;
  - *full* — every form, used only to complete the grid.
- The output is one word per line with its score. `data/` is added to `.gitignore`.

**Status: done.** Run `python3 tools/build-wordlist.py` (about 2 s). It needs:
- Hspell (`sudo apt install hspell`);
- `data/he_freq_50k.txt`, the [FrequencyWords](https://github.com/hermitdave/FrequencyWords) Hebrew list from OpenSubtitles 2018 (CC-BY-SA 4.0). The script prints the download command if the file is missing.

What it found:
- **Hspell format:** the dictionary is Hspell's "wzip" format in ISO-8859-8. Letters are appended to the current word; a number ends a word and says how many letters to remove before the next one. Decoding gives 469,509 forms, the same count as `hebrew.wgz.sizes`.
- **Prefixes are not included:** Hspell stores ו/ה/ב/ל/מ/ש/כ separately, and they are left out on purpose. Only 6% of newspaper answers have a prefix.
- **Coverage of the 1,539 newspaper answers:** 60% are in Hspell as-is, 6% with a prefix, and 34% are missing. The missing ones are almost all place names, people, foreign words and phrases (חרקוב, קרויצר, מתנבסתר). The 1,326 known answers are added; those not in the frequency list get score 21, the bottom of the common tier (it was 50 at first; see step 3).
- **Result:**
  - `data/words.txt`: 463,857 words in total, 24,707 of them common (score 21–67).
  - Common words by length: 2: 249 · 3: 1,829 · 4: 6,297 · 5: 8,676 · 6: 5,129 · 7: 1,810 · 8: 501 · 9+: 216.
  - `data/known-clues.tsv`: 1,365 real answer/clue pairs, to use as style examples in step 4.
- **Spot-check:**
  - Common words are everyday Hebrew (קפיצה, רפואה, מאסר, עמית).
  - Words only in the full tier are valid but awkward inflections (המחישיני, הושחלנו), so the filler should use them only as a last resort.

### 2. Black-cell pattern (`generator/pattern.py`)

- Place black cells at random, one at a time, keeping every rule after each step, until there are 26–34.
- Reject patterns whose word-length mix is far from the newspaper's (too many 2-letter words or words of 8+ letters).
- Optionally use mirror symmetry for a tidier look. The newspaper doesn't use it, so it is off by default.

**Status: done.** `python3 -m generator.pattern [seed]` prints a random pattern; tests: `python3 -m unittest discover -s tests`.

- **Limits** (`NEWSPAPER_LIMITS`), measured per puzzle on the 31 completed newspaper puzzles. A generated pattern must be within all of them:

  | | Range |
  |---|---|
  | Black cells | 26–34 |
  | Words | 42–52 |
  | Words per row/column | 1–4 |
  | Black cells per row/column | 1–5 |
  | 2-letter words | 0–10 |
  | Words of 7+ letters | 0–6 |
  | Longest word | ≤ 10 |

- **How it places black cells:** one at a time, only where the rules still hold. Each allowed place is weighted:
  - cutting a run longer than 6 letters is welcome (more weight the longer the run);
  - leaving a 2-letter piece is discouraged (×0.15 per piece).

  Without the weights, only 1.6% of patterns were within the limits (mostly too many 2-letter words). With them, 74% are, at about 25 ms per attempt, so a pattern takes about 35 ms.
- **Result:** 1,000 patterns, all valid and within the limits, all different. Across 300 patterns the length mix is:

  | Length | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
  |---|---|---|---|---|---|---|---|---|---|
  | Newspaper | 8.6% | 29.5% | 21.1% | 23.4% | 12.9% | 3.1% | 1.1% | 0.3% | 0.1% |
  | Generated | 9.5% | 29.7% | 25.1% | 16.3% | 12.8% | 4.2% | 1.5% | 0.5% | 0.3% |

  Averages: 30.4 black cells (newspaper 29.8) and 48.4 words (newspaper 48.2).
- **Interface for the filler** (`slots(pattern)`): it returns every word place as a `Slot` with kind, line, start, length and its cells in reading order (right to left / top to bottom). `to_strings` / `from_strings` convert to the app's grid format (`.` black, `_` letter).
- **All 31 newspaper patterns pass the same checks**, as a test.

### 3. Grid filler (`generator/fill.py`)

- A constraint-solving search with backtracking:
  - **Slots** are every word in every row and column, of 2+ cells.
  - **Index:** for each (length, position, letter), the set of matching words, stored as bitsets, so crossing letters can be checked fast.
  - **Order:** always fill next the slot with the fewest candidates; break ties by the most crossings.
  - **Candidate order:** try more common words first, with a little randomness so every run gives a different puzzle.
  - **Forward checking:** after each placement, a crossing slot with no candidates left means the search backtracks right away.
  - No answer may appear twice in the puzzle.
- Time limit of about 5 s per pattern. If the limit is reached, generate a new pattern (step 2) and try again, up to about 30 s in total.
- A cell between black cells in one direction (a "one-way" cell) only needs to be part of a word the other way. This is handled naturally, because only runs of 2+ cells are slots.

**Status: done.** `python3 -m generator.fill [seed]` prints a filled puzzle.

- **Filling is easy.** Hebrew without niqqud is dense: the common tier alone (24,707 words) fills a pattern in a median of 0.03 s (at most 0.14 s over 20 puzzles), almost always on the first pattern. So the full tier isn't used: `WordList.load()` loads the common tier by default, and the effort goes into word *quality* instead of speed.
- **What was implemented** (as planned above, with these details):
  - the bitset index is Python big ints, built once in about 0.3 s;
  - ties in the slot order are broken by slot order, not crossings (no need, given the speed);
  - **Breadth:** at most 30 candidates per slot (the 30 most preferred), so a hopeless pattern is abandoned quickly;
  - **Time limit** per pattern is 2 s (instead of 5 s), 30 s in total.
- **Word quality.** The first fills had two problems, both fixed:
  1. *Too many answers from solved puzzles* (about 21 per puzzle). They had score 50, above most ordinary words. `tools/build-wordlist.py` now gives known answers that aren't in the frequency list score 21, the bottom of the common tier. Now about 6 per puzzle.
  2. *Function words* (את, לא, אני, זה…) ranked highest, because the frequency list comes from subtitles. The newspaper's short answers are content words (בצר, תבן, רז, יקב), and the rare function word is clued by another meaning (את = "כלי חפירה"). The ~70 words with score ≥ 55 now get the priority of an average word (`TOP_SCORE` / `TOP_PRIORITY` in `fill.py`). They stay allowed, but no longer dominate.
- **Variety:** the candidate order adds Gaussian noise (σ = 15) to the priority. Over 20 puzzles, the most repeated words are real short words (מת, ועד, דם, גם), each in at most 4 puzzles.
- **Tests** (`tests/test_fill.py`, all 20 runs):
  - every row and column word, read straight from the grid, is in the list;
  - no word repeats in a puzzle;
  - the grid matches its pattern, with no final letters;
  - every puzzle is different, and a seed reproduces its puzzle;
  - there are also small hand-made cases: a fill that is impossible, and a word square whose only fill repeats its words.
- **Possible improvement:** many answers are verb forms (תילחמי, תחליטו). The newspaper prefers nouns and names. Hspell's `hebrew.wgz.desc` has the part of speech of each form, so the filler could prefer nouns. Since filling is so easy, it can afford that.

### 4. Clues (`hint-server.py`)

- One `claude -p` call for the whole puzzle, using the same setup as hints (model `opus`, no tools, JSON output with a schema):
  - The input is the list of answers, each with its row or column and its order.
  - The output is one short Hebrew clue per answer, in the style of Israel Hayom.
- Checks on the reply:
  - every answer received exactly one clue;
  - a clue must not contain its answer, or the answer's main letters, as a word.
- Clues that fail a check are requested again in a second, smaller call.
- The clues are assembled into definitions text in the newspaper format (`אופקי:` / `א. … / …`, `אנכי:` / `1. … / …`). The existing parser (`definitions.js`) then reads it unchanged.

**Status: done.** The code is in `generator/clues.py`, not in `hint-server.py`; the helper will call it in step 5. `generator/claude_cli.py` runs `claude -p` (no tools, no saved session, JSON schema), and the helper can share it.

`python3 -m generator.clues [seed]` generates a puzzle, writes its clues (a real Claude call), prints them, and saves the puzzle to `data/samples/seed-<n>.json` (git-ignored).

- **The prompt:**
  - Answers are sent numbered, with their final letter restored (שמ → שם), so they read as normal Hebrew.
  - The system prompt describes the newspaper's style:
    - short clues;
    - a clue matching the answer's grammatical form (תחליטו → "תכריעו");
    - another meaning for a function word (את → "כלי חפירה");
    - tags such as (עגה) only when they help;
    - every clue different;
    - clean, family-newspaper clues.
  - It adds 40 random real clues from `data/known-clues.tsv` as style examples, leaving out this puzzle's own answers.
- **Checks on each clue** (`clue_problem`, plus a repeat check):
  - not empty, at most 60 characters, no `/`;
  - nothing the parser could read as a line label ("ב." or "3.");
  - no word of the clue is the answer, contains it (answers of 3+ letters), or is the answer with prefixes (ו/ה/ב/ל/מ/ש/כ), with final letters normalized;
  - not the same as another clue in the puzzle, ignoring punctuation.

  Failed answers are asked again, alone, up to 2 more times. A clue that still fails is kept and logged.
- **Round trip:** a test runs the app's real parser (`definitions.js`, through Node) on the definitions text of 5 generated puzzles. Every line is recognized and every clue comes back exactly, including commas, parentheses and ר"ת.
- **Result on 6 real puzzles:**
  - **Quality:** no clue leaked its answer. The clues read naturally:
    - the grammatical form matches (צנחו → "קפצו ממטוס", נישאתי → "התחתנתי");
    - they show real knowledge (קולונל → "אלוף משנה", פתור → "עירו של בלעם", קינן → "בן אנוש (מקראי)");
    - function words get clever clues (וו → "מתלה למעיל", כפי → "כמו ש-").
  - **Cost and time:** $0.07–0.27 and 31–42 s per puzzle, in one call. The cost varies, probably with Claude's prompt cache.
  - **Mistakes:** occasional factual slips (נרי → "הפתילייה שלי", which is a different object). Solving aids (step 6) will cover these.
- **Fixes made after the first five puzzles:**
  - *Vulgar answers* came from the subtitle frequency list (שרמוטה, מחורבנות). They are now removed by `tools/blocked-words`: 55 exact forms, reviewed so that innocent words containing them stay (מזון, חזיון, אחראי, אנסה). Edit the list and rebuild the word list to extend it. Mild slang (מזורגגת) stays, tagged (עגה) like in the newspaper.
  - *Words that don't belong in a puzzle* (valid Hspell forms that are odd, archaic, non-standard or too awkward) go in a second list, `tools/unwanted-words`, so `blocked-words` stays for offensive words.
    - Same format: one exact form per line, either final-letter form, `#` for comments, and a note after a word (`המחישיני  # awkward`).
    - The build reports how many words each list removed, and warns about a line that isn't a single word instead of ignoring it.
    - **👎 in the app** adds the answer under the cursor to this file through the helper (`POST /unwanted`: one validated Hebrew word, plus the seed for the note). The helper also drops the word from the word list in memory (`WordList.remove` clears its bit, so it is never a candidate again).
    - **When an edit takes effect:** the helper leaves out the words of both lists whenever it loads `words.txt`. So a hand edit takes effect on the next helper start, even before a rebuild; rebuilding keeps `words.txt` itself in step.
    - **Shared code:** `generator/blocklists.py` reads and appends the lists, for both the build and the helper.
  - *Repeated clues* in one puzzle (ירו and תירו were both "פתחו באש") are now rejected and asked again.

### 5. Fairness check (optional, later)

A blank crossword is fair only if the clues and the rules lead to one grid.

- **Light check (planned):** run the app's existing logic (`runClueRanges`, `locateClue`) on the empty grid with the generated clue counts, and confirm that every line can be solved.
- **Full uniqueness solver (not planned now):** prove there is exactly one possible grid. This is a project of its own.

### 6. Helper endpoint and app integration

- **`POST /generate`** on the helper. It follows the same rules as hints: only the app's own origin is accepted, and the `null` origin is refused.
  - Request: `{ "difficulty": "common" | "full" }`.
  - Response: `{ "definitions": "<text>", "solution": ["<row 1>", …], "seed": <n> }`.
- **🎲 צור תשבץ** button among the file buttons. It is shown only when the helper is reachable, like 💡.
  - It shows progress while working: building the grid… writing clues…
  - When done, the puzzle loads like a file: definitions filled in, grid empty, undo history cleared.
  - If the current puzzle has unsaved changes, it asks first (needs an unsaved-changes flag).
- **Solving aids** (only for puzzles that have a solution):
  - **✔ בדוק** (check) marks wrong letters and wrong black cells in red.
  - **Reveal** shows one letter or one word.
- **File format:** an optional `"solution"` field (12 strings, like `grid`), plus `"generated": { "seed", "date" }`. Older files and newspaper puzzles don't have it. The version number stays 2, and older app versions ignore the new fields.

**Status: done (steps 5 and 6).** User-facing description: [PLAN.md → New puzzles](PLAN.md#new-puzzles--צור-תשבץ).

How it was built, and where it differs from the plan above:
- **`POST /generate`** (`hint-server.py`):
  - **Request:** `{}` or `{ "seed": n }` (0 ≤ n < 10⁹; a random seed if none). There is no `difficulty`, because the full tier turned out to be unnecessary (step 3).
  - **Response:** `{ definitions, solution, seed, cost_usd, seconds }`.
  - **Errors:**
    - 400 for a bad request; 403 for an origin that isn't allowed (including `null`);
    - 429 while another puzzle is being generated (one at a time);
    - 503 if `data/words.txt` is missing, with the command to build it;
    - 502 or 504 if Claude fails.
  - The word list is loaded on the first request (about 0.3 s) and kept.
  - The console logs each request and its time and cost. A clue still rejected after retries is logged too.
- **One Claude runner:** the hint call now uses `generator/claude_cli.py` too. `hint-server.run_claude` is looked up at call time, so tests can replace it.
- **The button sits next to 🔍 חלץ טקסט**, not among the file buttons. That row is already full at 1280 px, and a generated puzzle is an alternative source to the newspaper.
  - It is **always shown**, like 💡, rather than only when the helper is reachable. Checking reachability on every page load would make Chrome ask for local-network access even when no hint or puzzle is wanted. If the helper isn't running, a click says so.
- **Progress:** a seconds counter on the button ("⏳ 12 ש׳") and in the status line. The two stages aren't shown separately, because building the grid takes under a second.
- **Unsaved changes:** instead of a dirty flag, the dialog appears whenever a puzzle is on the screen (any letter, black cell or definitions text). On an empty screen it starts right away.
- **Save name:** after generating, Save suggests `generated-<date>-<seed>.json` instead of the last file's name.
- **Tests:**
  - `tests/test_server.py` (8 tests, fake Claude): generation, same seed → same puzzle, bad requests, origins, one-at-a-time, a missing word list, and `/hint` after the refactor.
  - A Playwright run covers 22 checks with a canned puzzle, and the same flow with the real helper and Claude: 29 s, $0.065, 48 clues for 48 words, no red labels, and the solution kept through save and load.
- **A bug found by the endpoint test:** the repeat check compared clues by Hebrew letters only, so "מספר 4" and "מספר 47" counted as the same clue. It now ignores only spacing and punctuation.
- **Solving aids (step 6):**
  - **Where:** a row of buttons under the grid (✔ בדוק · 🔤 גלה אות · 📖 גלה מילה), shown only when the puzzle has a solution. At 1280×800 the row shrinks the cells from 39 to 36 px, and the page still fits.
  - **Check:** it marks both wrong letters and wrong black cells. Black cells you haven't marked aren't counted as missing, so a puzzle with every letter right is solved.
  - **Reveal word:** it includes the black cells at the word's ends, since in a blank crossword they are hidden too. On a cell with no word in the current mode, it reveals the other direction's word and switches the mode.
  - **Undo and marks:** reveals go through the undo history. Each mark remembers the value it was about, and is dropped once the cell changes (`syncMarks`, run after every change and every undo).
  - **Tests:** a Playwright run of 15 checks covers:
    - the buttons are hidden for newspaper puzzles;
    - wrong letters and wrong blacks are marked, and the counts are right;
    - fixing a cell clears its mark;
    - reveal and its undo, and a black cell;
    - a word with its ends, and the switch to the other direction;
    - 🎉 with blacks unmarked;
    - the marks are cleared when another puzzle is loaded.

## Steps

| # | Step | Done when |
|---|---|---|
| 1 ✅ | Word list: Hspell extraction, normalization, frequency scores | `data/words.txt` exists; spot-check of 100 random words looks right |
| 2 ✅ | Pattern generator + tests | 1,000 patterns, all obey the rules; length mix close to the table above |
| 3 ✅ | Grid filler + tests | 20 runs: every row and column word is in the list, no word repeats, median time < 10 s |
| 4 ✅ | Clue generation + leak check | 5 generated puzzles read naturally; no clue leaks its answer |
| 5 ✅ | `/generate` endpoint + 🎲 button + loading into the app | Playwright: generate → puzzle shown → save and load again |
| 6 ✅ | ✔ בדוק / reveal + `solution` in the file format | Playwright tests for check and reveal |
| 7 | Light fairness check, difficulty setting | — |
| 8 | PLAN.md, `?v=` hashes, `startHint.sh` notes (Hspell requirement) | — |

## Cost estimate

### Building the feature

This is a rough estimate, based on similar features earlier in this project.

| Part | Work sessions (Claude Code) | Notes |
|---|---|---|
| Word list (step 1) | 1 | Most of the uncertainty is in Hspell's data format |
| Pattern + filler (steps 2–3) | 1–2 | The core algorithm; the tests take most of the time |
| Clues + endpoint + UI (steps 4–6) | 1–2 | Similar in size to the hints feature |
| Fairness check, polish (steps 7–8) | 1 | Optional |

- **Time:** about 6–10 hours of active work in total, spread over 4–6 sessions, plus your own testing in between.
- **Tokens:** roughly 15–30 million input tokens (mostly cached re-reads of the code, which cost much less) and 0.3–0.6 million output tokens.
  - On a Claude subscription this comes from your usage limits, not from a separate bill.
  - Step 3 is the least predictable. If the fill turns out to be hard (for example, too few common words of length 6–7), tuning it could take one more session.

### Running it (per generated puzzle)

- **Grid:** free, runs locally in a few seconds.
- **Clues:** one `opus` call. Measured in step 4: $0.07–0.27 and 31–42 s per puzzle. A retry for rejected clues adds a smaller call.

## Risks

- **Fill quality:** without names and phrases, some grids may need rare inflected forms (for example וכשהתבקשנו). The *common* tier and the commonness score reduce this; it can be measured in step 3.
- **Clue accuracy:** Claude may write a clue that fits a different word, or that is unclear for an unusual inflection. The check in step 4 catches leaks, not wrong clues. Reveal and check let you recover.
- **Multiple solutions:** until the full uniqueness check exists, a generated puzzle may allow more than one grid. ✔ בדוק compares against the generated solution, so a valid alternative answer would be marked as wrong.

## Ideas for later

- **Difficulty by word count (measured 2027-01-02, left unchanged for now).** The 59 solved newspaper grids have 42–58 words: median 48, 80% between 44 and 52, at most 3 words and 3 black cells in any row or column, and always an even count (symmetric grids). The generator's limits (`NEWSPAPER_LIMITS` in `helper/generator/pattern.py`) allow 42–54 words and up to 4 words and 5 black cells per line; its grids come out at 45–54 words, median 51. More words means more short words (a 54-word grid has about 26 words of 2–3 letters, a 47–48-word grid about 15–18), so a solver could pick the difficulty in the 🎲 dialog by the maximum number of words, e.g. easy up to 46, normal up to 50, hard up to 54. Check how fast grids are still found and filled at each level, since short answers are what the collection lacks (📊 on the tools page).
