# Puzzle generator: how it works and how to tune it

A practical guide to the 🎲 puzzle generator: the data it uses, the flow from button to puzzle, the everyday procedures, and every setting you can change.

For the design history and measurements, see [GENERATOR-PLAN.md](GENERATOR-PLAN.md). For the app itself, see [PLAN.md](PLAN.md).

**Where things are:** `puzzle/` (the puzzle, on GitHub Pages), `manage/` (📚 and 🧭), `tools/` (the tool scripts and the 🛠 page), `helper/` (the local helper and the `generator/` package). Start the helper with `helper/startHint.sh`: it opens 📚 at http://127.0.0.1:8765/manage/; the puzzle is at …/puzzle/ and the tools at …/tools/. Run the tools from the project folder, e.g. `python3 tools/write-hints.py`.

## The flow at a glance

```
🎲 Generate Puzzle (app)
   │  POST /generate
   ▼
helper/hint-server.py (local helper)
   1. Pattern   helper/generator/pattern.py   black cells shaped like the newspaper's        (~35 ms)
   2. Fill      helper/generator/fill.py      every row/column word is a collected answer    (median ~1.5 s)
   3. Clues     helper/generator/clues.py     each answer gets one of its real clues         (instant)
   │  { definitions, solution, seed, seconds, patterns }
   ▼
app: definitions list + empty grid; solution kept for ✔ / 🔤 / 📖 / 👎
```

Everything runs locally. Generating uses no AI and costs nothing. (Claude is used only once, offline, to shorten Wikipedia definitions when entries are added.)

## 1. The collection

### What it is

`data/collection.tsv` is a table of answers with their clues, one pair per line: `answer<TAB>clue<TAB>source<TAB>where`.
- **answer:** as the answer is normally written: final letters, and where needed a space, hyphen, geresh or gershayim (`שלום`, `קב ונקי`, `ג'מייקה`, `צה"ל`). Its **grid form** is the letters alone, without final forms (`שלומ`, `קבונקי`, `גמייקה`, `צהל`): the generator, the word lists, duplicate checks, lengths and patterns all use the grid form (`grid_form()` in `helper/generator/collection.py`).
- **clue:** the clue as printed in the newspaper.
- **source:** `puzzle` (a solved newspaper puzzle), `wikipedia` (see "Adding from Wikipedia" below) or `manual` (added in the editor).
- **where:** the puzzle and line it came from (`2025-10-31 א`), the Wikipedia article title, or the date it was added in the editor.

An answer may have several lines, one per different clue. A pair repeated in another week is kept once (two spellings of the same grid form with the same clue count as the same pair).

Today (2026-12-17) it holds 2,709 pairs for 2,660 answers: 1,831 pairs from puzzles, 853 from Wikipedia and 25 added by hand.

`data/` is **not in git**, because the newspaper's clues aren't ours to publish.

### Importing solved puzzles

The collection is the **master copy**. Each solved puzzle is imported into it once:

```bash
python3 tools/build-collection.py     # or: tools/build.sh   (about a second)
```

- **What is imported:** each newspaper puzzle in `~/Insync/Crosswords` that isn't listed in `data/imported-puzzles` yet. Its solved answers are added with their clues, and its name is added to the list.
- **Answers set with Ctrl+E:** a word with `answers` (set with Ctrl+E in the app) adds those answers with its clue instead of the grid's answer: a fuller spelling, or several answers to one clue. Such a word counts as solved even if its cells aren't filled.
- **Spelling:** the grid's answer gets its final letter (אבירמ → אבירם). An answer set with Ctrl+E is taken as written.
- **Skipped:** generated puzzles (files with a `solution`), and pairs already in the collection.
- **Unfinished puzzles wait:** a puzzle with an unsolved word (a `_`, or no clue) isn't imported until it is finished, and the command lists it as "waiting". `--include-unfinished` imports its solved words now.
- **Your edits are safe:** an imported puzzle is never read again, so nothing overwrites what you changed in the editor. A fix in a puzzle file after it was imported doesn't reach the collection; fix it in the editor instead (or delete the puzzle's line from `data/imported-puzzles` and run the import again, which adds its pairs that aren't in the collection).

Run it when you save newly solved puzzles. The helper notices the changed file on the next 🎲, so there's no need to restart it. Or from the browser: **🛠 Tools** → Newspaper puzzles, which lists the new puzzles in the folder (finished, or how many words are unsolved) and has an "Include unfinished" switch.

### The editor (📚)

`helper/startHint.sh` starts the helper and opens it, at http://127.0.0.1:8765/manage/ (the puzzle has no link to it: the puzzle is for solvers).

- **One box, "חיפוש והוספה", for both searching and adding:** its two fields, תשובה and הגדרה, filter the list as you type (the answer field by answer, letters only, and any of its comma-separated parts; the clue field by clue text). **➕ הוסף** (or Enter) adds what's in them, when both are filled; with one empty, Enter just searches. So before adding you already see whether the answer or the clue is there. **✖ ניקוי** empties both and shows the whole list. Below them: filter by length, source and state; sort by answer, length or source. **❔** opens the legend of the buttons.
- **✏️ Edit** the answer or the clue (Enter saves, Esc cancels). A new spelling of the same answer (the same letters, e.g. `קבונקי` → `קב ונקי`) applies to all the answer's clues. **🗑 Delete** (a second click confirms). **➕ Add:** one clue with one answer or several, separated by commas (`גאז, ראפ`); answers it already has are skipped. The box stays in place while the list scrolls (on a window under 640px tall it scrolls away). **Double-click a row** to copy its clue, with all the answers it has, into the fields (the list then shows that clue's answers): type more answers after the last comma, or change the clue to give the same answers a new one. After adding, the answer field is emptied and the clue stays, so the list shows the clue with all its answers. **↩ חזרה לשורה** then returns to the list as it was, with its search and filters, scrolled to the double-clicked row, so you can go on browsing from there.
- **🚫** stops using an answer in new puzzles (all its clues). It adds the answer to `tools/unwanted-words`, like 👎. **✅** brings it back. Answers in `blocked-words` show as "חסום" and can only be changed in the file.

Every change is written to the collection at once and is final: the next 🎲 uses it without a restart, and imports never undo it. Deleting a Wikipedia row (or changing its answer) also records the word in `data/wikipedia-skipped.tsv`, so a later Wikipedia run doesn't pick it again. Pairs you add are marked `manual`.

### Spelling suggestions

Most answers came from puzzle grids, which have no spaces or geresh. `tools/review-answers.py` lists answers that are probably written differently:

```bash
python3 tools/review-answers.py                  # about a second; a couple of minutes when there are new two-word guesses to count
python3 tools/review-answers.py --build-titles   # first re-read the titles from the Wikipedia dump (a few minutes)
```

Or from the browser: **🛠 Tools** (🛠 כלים in 📚's header, http://127.0.0.1:8765/tools/) → Spelling suggestions → Run.

- **כך בוויקיפדיה / בוויקימילון:** a Wikipedia or Wiktionary title has the same letters with a space, geresh, gershayim or hyphen (`גמייקה` → `ג'מייקה`, `קבונקי` → `קב ונקי`). Skipped for answers that are words as they are (common, or a one-word title), and for answers of 2–3 letters (mostly acronyms).
- **אולי שתי מילים:** two common words with the same letters, which appear together in Wikipedia's text at least 5 times (`משכידו` → `משך ידו`). About half are right.
- **אולי פ רגילה בסוף:** ends with ף, but usually written with a regular פ (loanwords: `טרמף` → `טרמפ`).

In the editor, choose **מצב → הצעות כתיב**. Each suggestion shows next to its answer: **✔** writes the answer that way in all its pairs, **✖** dismisses it for good (`data/answer-suggestions-dismissed.tsv`). Run the tool again after importing new puzzles.

### Adding from Wikipedia

```bash
python3 tools/add-wikipedia.py                 # the next 200 entries (about $0.40)
python3 tools/add-wikipedia.py --dry-run       # only show which entries would be picked
python3 tools/add-wikipedia.py --count 100 --category "מקומות וגאוגרפיה"
python3 tools/add-wikipedia.py --stats         # per category: how many can be picked, collected, rejected, waiting, left
python3 tools/add-wikipedia.py --count 50 --category "מקומות וגאוגרפיה" --preview   # into the waiting area, to review first
python3 tools/add-wikipedia.py --count 50 --min-len 2 --max-len 4 --preview   # only short answers (the scarcest: see below)
python3 tools/add-wikipedia.py --count 50 --max-len 10 --words 2 --preview          # also longer answers and two-word titles (ים המלח)
```

The source is `Wikipedia/categories/all_categorized.csv`, built by your scripts in `Wikipedia/`. Its definitions are the articles' first sentences. The tool works in three steps:

1. **Select:** from the category (default "מושגים ושמות עצם"; commas and spaces in the name don't matter, so "טבע מדע ורפואה" or the file name טבע_מדע_ורפואה also work, and an unknown name lists the real ones), it keeps single words of 3–7 letters (`--max-len` and `--words` widen this: `--words 2` takes titles like "ים המלח", whose answer as written keeps the space) and drops placeholder definitions ("קטגוריה:…") and surnames or first names. It ranks the rest by **fame**, the article's sitelinks on Wikidata (how many language editions have it), as 🧭 does, and takes the top `--count`. Bot-made wikis (Cebuano, Waray), which have articles on every village in the world, aren't counted, and a definition about Israel gets 2 more points (an Israeli village has few articles abroad). The sitelinks of all ~550,000 Hebrew articles come from one QLever query (about 2 minutes, free) and are cached in `data/wikipedia-fame.tsv`; the query runs again only with `--refresh-fame` (or when the cache isn't from a full fetch); a title missing from a full cache has no Wikidata item, so it counts as 0. (If QLever is down, the missing titles are looked up on Wikidata's API instead, 50 at a time; it rate-limits, so that's slow.) The counts are the same as the API's: on 22,985 titles, all matched within 2. `--rank freq` uses the old rule instead: only words in the subtitle frequency list (`data/he_freq_50k.txt`), most common first. That rule picked places whose names are ordinary words (אדירים, מנוחה), which is what went wrong in geography.
2. **Shorten:** Claude gets 50 entries per call, with the category's name and 40 of your solved clues as style examples. It turns each definition into a short clue, or rejects the entry (the title of a work, a brand, a name, an obscure word, a village abroad). **The category decides which meaning it clues:** in "מושגים ושמות עצם" the familiar everyday sense when the article is about a rare one; in every other category the article's subject (אדירים → "מושב בחבל תענך", not "עצומים"). The prompt is `docs/prompts/wikipedia.md`: edit it freely, and try a change with `--count 20 --preview`. Code then rejects a clue that contains the answer (חצי → "מחצית"), is over 40 characters, or contains `/`.
3. **Save:** accepted entries are added to the collection (`source=wikipedia`). Rejected ones go to `data/wikipedia-skipped.tsv` with the reason.

The prompt tells Claude to base the clue on the definition, not on the word's meaning in another language, and to clue the whole meaning, not a kind or example of it. Both came from mistakes in generated puzzles: קלויסטר for מנזר (in Hebrew it's the walkway around a monastery's courtyard), and רעמה, בלורית for שיער.

**Checking existing clues:**

```bash
python3 tools/check-wikipedia-clues.py         # the one-word Wikipedia clues (about $0.45 for 227)
python3 tools/check-wikipedia-clues.py --all   # every Wikipedia clue
```

Claude checks each clue against its Wikipedia definition and writes the suspects, with the problem and a suggested clue, to `data/clue-check.tsv`. Nothing in the collection changes; fix what you agree with in the 📚 editor. The check catches clues that are too narrow, vague, or about a rare sense. It does not catch a loanword Claude itself misunderstands (it believes קלויסטר means מנזר, from the German *Kloster*), so those still need your eye.

**Reviewing before adopting (`--preview`):** the results go to `data/wikipedia-preview.tsv` instead of the collection, and nothing else changes. You review them in **🧭 מועמדים** with the source **ויקיפדיה (Claude)**, next to the Wikidata items and with the same tools (see "Picking candidates" below): the answer with 🔗 and W for the article's first paragraph (edit the answer in place, e.g. to drop a leading ה: הנגב → נגב; the article's title stays in the pair's `where`), Claude's clue (edit it in place), and the article's definition in grey under it. Enter or ✔ adopts it as edited into the collection (`source=wikipedia`); Delete or ✖ rejects it to the skipped list. Untouched items wait for later. Claude's own rejections are in the "שנדחו" view with its reason; ↩ brings one back (with no clue yet: write one). The items of the last run are marked **חדש** and come first (the helper remembers its runs until it restarts). `--stats` prints each category's numbers.

**Running from the browser:** **🛠 Tools** → Wikipedia entries: category (each with its "left" count for the chosen lengths and words), how many (up to 200), the answer length from–to (2–12 letters) and words (1–3), then Run.

**Which lengths:** a generated grid has about 50 words: roughly 9% of 2 letters, 30% of 3, 25% of 4, 16% of 5, 12% of 6 and 7% of 7 or more (the newspaper's mix is close). The collection has far fewer short answers than that (in January 2027: 3% of 2 letters and 18% of 3, against 27% of 5), so the same short words keep coming back in generated puzzles. A run of 2–4 letters (`--min-len 2 --max-len 4`) brings exactly those; the default range stays 3–7. A 2-letter answer counts as given away only when the clue has it as a word of its own (קן in "קן ציפור", not in "קנה"). The helper runs `tools/add-wikipedia.py --preview` with those options, the same command as in the terminal; the output pane shows its progress by batches and its log. You can leave the page and come back. Stop ends it like Ctrl+C; the tool saves after each batch of 50, so what was done stays. When it ends, "Review in 🧭" opens the candidates page on the Wikipedia items, the new ones first. One run at a time; the helper accepts only these options, checked.

**The numbers, current:** 🛠 Tools → **📊 Answer lengths** (or `python3 tools/answer-lengths.py`, free) shows, per length, what a grid asks for (*desired*: the slots of 300 generated grids) against the collection's usable answers (*actual*: without the words on the lists), as a chart and a table: answers *per slot* (how many answers of that length for each slot of it in one grid; low means the same words come back) and how many *to add* so every length reaches its share without removing any. The first count takes about 20 seconds and is cached in `data/length-demand.json`; ↻ Recalculate reads the collection again. A button there opens the Wikipedia entries with the 2–4 letter range.

**Category stats:** *eligible* = one word, 3–7 letters, a real definition (what a run can pick); *collected* = already in the collection from any source; *rejected* = skipped before or on a word list; *waiting* = in the preview; *left* = what the next runs can still pick. As of 2026-12-31: מושגים ושמות עצם 5,843 left, מקומות וגאוגרפיה 3,534, טבע, מדע ורפואה 907, תרבות, אמנות ובידור 715, אישים 442, היסטוריה, צבא ופוליטיקה 117, ספורט 30. (With the old frequency rule, the main category was used up and the others had 3–261 left.)

**How it remembers:** a word is never picked again if it's already in the collection, in `wikipedia-skipped.tsv`, waiting in `wikipedia-preview.tsv`, or in either word list. Changing the rules (`--max-len`, `--words`, `--rank`) doesn't bring any of those back. On 2026-12-31, Claude's 286 rejections from the old runs (under the old prompt and the frequency rule) were cleared from the skipped list, so they get a second look; the pairs you deleted in 📚 were kept. So each run takes the next most common words.

**Removing a Wikipedia entry:** delete it in the editor (📚), which also records it as skipped. (Deleting the line from the file by hand doesn't, so the next run would pick it again.)

The first run (2026-12-13) took 200 entries: 174 added, 26 skipped, $0.38. Claude clues the familiar meaning when the article is about a rare one (כדי → "על מנת", although the article is about an amora).

### Picking candidates: Wikidata and Wikipedia (🧭 מועמדים)

Wikidata has places, people and things with a Hebrew name and a short Hebrew description, which is already a clue ("בירת אלבניה", "סופר רוסי"). Many are obscure, so you pick them by hand, best known first:

1. **Download (once, and whenever you want a fresh list):** `python3 tools/wikidata-download.py` (about 10 minutes, longer when a service asks it to slow down; free, no AI; it saves after each category, so a failure keeps what was done). For 24 categories (countries, cities, rivers, mountains, islands, chemical elements, instruments, foods, writers, poets, composers, painters, scientists; and nature and science: mammals, birds, fish, reptiles and amphibians, insects, plants, diseases, organs, minerals, chemical compounds, units) it asks Wikidata's public query service (for nature and science, QLever, a faster free Wikidata engine: the tree of life is too heavy for the main service; animals and plants at the species, genus or subspecies level) for the items that have a Hebrew Wikipedia article and enough articles in other languages, with each item's *sitelinks* (the number of language editions with an article: London ~360, a small town ~20). It writes `data/wikidata-candidates.tsv`; your decisions are kept. `--only ערים,הרים` refreshes some categories and keeps the rest. Or from the browser: **🛠 Tools** → Wikidata candidates, with a checkbox per category (and its current number of candidates); none ticked means all; Stop keeps the categories done. A person is offered by surname (ויליאם שייקספיר → שייקספיר), a species without מצוי (קרפיון מצוי → קרפיון), and a place without its kind when the description already says it (נחל סנאים, "נחל בישראל" → סנאים; also הר, נהר, האי, גבעת, ואדי…, but not before the article: הר הכרמל stays whole); the full name is shown under the answer. **Places in Israel** (and the Golan) are the exception for mountains, rivers and cities: a Hebrew article is enough, since an Israeli hill or stream rarely has articles abroad (הר כחל, נחל דליות). Wikidata must name Israel as the country or place them in the Golan; a few Hermon peaks it lists only under Syria (הר שיאון) are missed.
   - It replaces `Wikidata/Wikidata.py`, which asked for items that are directly an "instance of" the category. That misses most of them (Paris is a "capital", a kind of city), finds no people at all (a writer is an instance of "human" with the occupation writer), and kept an arbitrary 3,000 per category.
2. **Fame:** log2 of the sitelinks, plus up to 1 point when the word is common in Hebrew subtitles. The bonus is small on purpose: many place names are also ordinary words (איפה is a town in Nigeria), and their frequency says nothing about the place. A place in Israel gets 2 more points. A generic item ranks just above its best-known variant (חסידה before חסידה לבנה, תה before תה ירוק), marked "כללי ל-N" under the answer; not for people and places, where a shared start is a coincidence (באר, באר שבע).
3. **The page:** 🧭 מועמדים in the 📚 editor's header (or http://127.0.0.1:8765/manage/candidates.html). It has two sources, chosen with **מקור**: ויקינתונים (these items; the clue is the Wikidata description) and ויקיפדיה (Claude) (the entries waiting from `add-wikipedia.py --preview`, see "Adding from Wikipedia"; the clue is Claude's, the article's definition under it). Each row has its source as a tag. The controls follow 📚's layout: search on the first line (the answer, the clue, the article's definition), then length (letters in the grid; the short ones are the scarcest, see 📊 on the tools page), source, category, view and fame, with ✖ to clear them and ❔ for the keys. Each menu counts what the others leave. The list is sorted by fame (the same scale for both: log2 of the sitelinks, plus the bonuses), and the slider hides the less known. The clue can be edited in place.
4. **Keys:** ↑/↓ move · Enter or + adds to the collection (`source=wikidata`) · Delete or − rejects · N edits the answer · E edits the clue (in both, Enter adds and Esc leaves). **W** or 🔗 next to the answer opens the article's first paragraph under the row (from Wikipedia's summary service), with a link to the full article (Ctrl+click on 🔗 opens it directly). Select a few words in it and **← להגדרה** makes them the clue; a warning shows if they contain the answer. While it's open it follows ↑/↓; Esc or a click elsewhere closes it.
   - **Editing the answer** drops a name's kind when the clue already says it: נחל שורק → שורק for "נחל בישראל". The Wikidata name is kept in the pair's `where` ("ויקינתונים: נהרות · נחל שורק"), so the item stays hidden from the list; the same holds when you rename a Wikidata answer later in 📚. Nothing you do on the page changes `wikidata-candidates.tsv` (only the download writes it): your answer and clue go to the collection, and the item keeps its original text.
5. **Memory:** rejected Wikidata items go to `data/wikidata-rejected.tsv`, rejected Wikipedia items to `data/wikipedia-skipped.tsv` (they stay in the waiting file, marked, so the page can bring them back), and aren't shown again; the "שנדחו" view shows them, and ↩ (or Enter) brings one back. Items on the word lists are hidden. Accepted items move to the **"שנוספו"** view, with the pairs accepted for them; there ✔ (or Enter) adds another clue, and ↩ next to a pair takes it out of the collection (with none left, the item is back in the list). A pair belongs to its item by the name recorded in `where` and the category, so accepting מונה for קלוד מונה doesn't mark the island מונה, and קניה the country doesn't mark the city. When the collection already has the word from elsewhere (a newspaper puzzle, Wikipedia), the item stays in the list with those pairs shown under the description: usually another meaning (קוק — ההר הגבוה בניו זילנד, for the singer), so you decide whether this one deserves a clue too. Only when a pair has the very same clue as the description does the item count as added. Deleting a Wikidata pair in 📚 rejects the item.
6. **Changed your mind after adding?** In 🧭's "שנוספו" view, ↩ next to a pair returns it to the candidates, for both sources (a Wikipedia pair goes back to the waiting items with its clue). In 📚, a Wikidata pair has a **↩** button: it takes the pair out of the collection and returns the item to the list, as if it had never been decided (🗑 instead rejects it for good).

### More answers for a category clue (🧩 להרחבה)
Many clues name a category: עיר באיטליה, יסוד כימי, צייר צרפתי. More answers for them make puzzles more varied.
1. **The list:** in 📚, the "מצב" menu → **🧩 להרחבה**. It shows each clue once, with its answers, most answers first. A clue is listed if it has 2 or more answers, or starts with a category word (עיר, נהר, הר, מדינה, צייר, סוג, קיבוץ…; `CATEGORY_WORDS` in `helper/generator/expand.py`). The search box and length filter still apply.
2. **🔎 עוד תשובות:** the helper sends Claude the clue and its answers, and asks for up to 15 more well-known ones that fit exactly. It takes about 10 seconds and costs 1–2 cents (shown in the status line). Each suggestion is then looked up on Hebrew Wikipedia. One with no article is grey, marked "?", and starts unticked. One already in the collection ("באוסף: …" shows its other clues) also starts unticked: adding it gives the word another clue, not a new word. The rest start ticked, with 🔗 to the article.
   - The kind the clue names is dropped, as in your collection: for "הר באפריקה", הר קניה becomes קניה (but הר השולחן stays whole). The Wikipedia check still uses the full name.
   - Claude's note under the list may warn about doubtful ones (e.g. הר סיני is in Asia).
3. **Adding:** tick the good ones and click **➕ הוסף מסומנות**. They're added with the same clue, as manual pairs. **🔎 עוד** asks for more, without repeating earlier suggestions.
4. **✔ סיימתי** marks a clue as visited: it moves to the end of the list, greyed, with "✔ נבדקה" and the date, and you can still open it and ask for more later. **↩ לא נבדקה** removes the mark. The marks are kept in `data/expand-done.tsv`.

### Removing words

Two lists, both in git:

| File | For |
|---|---|
| `tools/blocked-words` | vulgar, sexual or offensive forms |
| `tools/unwanted-words` | answers you don't want in generated puzzles |

Format of both files:
- One word per line, in its exact form. Final letters can be written either way (שלום or שלומ).
- `#` starts a comment: a whole line, or a note after the word.
- A multi-word answer is written joined (שלוםעולם).

The collection file itself keeps every answer; the helper drops the listed words when it loads it.

| Way | Takes effect |
|---|---|
| **👎** in a generated puzzle: the answer under the cursor → confirm | immediately: added to `unwanted-words` with a note (date, puzzle seed) and dropped from the helper's memory |
| Edit either list by hand | on the next helper restart, or the next change to the collection |

To bring a word back, delete its line from the list, then restart the helper.

### Prepared hints (💡 in generated puzzles)
Each pair can have two hints written in advance by Claude, so 💡 in a 🎲 puzzle answers at once, with no live call: first **💡 a nudge** (the field or kind of answer, up to 5 words), then **💡💡 a stronger hint** from a different angle (up to 10 words). After those the hint box points to ✚, 📏, 🔤 and 📖. A clue without prepared hints falls back to the live 💡; newspaper puzzles always use the live one.

```bash
python3 tools/write-hints.py --count 50 --random   # a sample, to check the hints and the cost
python3 tools/write-hints.py                       # all pairs without hints (stop with Ctrl+C any time)
python3 tools/write-hints.py --count 20 --redo     # try an edited prompt on pairs that already have hints
```

Or from the browser: **🛠 Tools** (🛠 כלים in 📚's header, http://127.0.0.1:8765/tools/) → Prepared hints: how many, the model, random, redo, then Run. The tools page has three panes: 1. the tools (with search, a Claude / Free filter, and each one's count: here, the pairs still without hints); 2. the selected tool's options, with the same run as a command line to copy; 3. the output: the current run with a progress bar (by batches, or by categories for the Wikidata download), its log, and the last 8 runs with theirs. The run goes on if you leave the page. Stop ends it like Ctrl+C (what was written is saved). The helper runs one tool at a time and accepts only these options, checked.

- **The prompt** is `docs/prompts/hints.md`: edit it freely; the next run uses it. Text between `<!--` and `-->` isn't sent.
- **Model:** `sonnet` (the latest Sonnet) by default; `--model opus` for the stronger one (it cost $0.13 per 50 pairs in the first trial).
- **Stopping:** Ctrl+C in its terminal. The file is saved after every 50 pairs, so at most the batch in progress is lost; run it again to continue where it stopped.
- **Checks:** a hint that contains the answer (one of its words of 3+ letters, or the whole answer as a word) is dropped, and the pair is tried again on the next run.
- **Kept in** `data/hints.tsv` (answer, clue, nudge, hint, date), matched by the answer's letters and the clue, so a respelled answer keeps its hints but a changed clue doesn't. The helper sends each generated puzzle's hints with it, and they're saved in the puzzle.
- **In 📚:** a pair with hints shows 💡 after its clue; hovering shows them. מצב → "💡 עם רמזים" or "בלי רמזים" lists the pairs with or without them. ✏️ opens them for editing under the clue; clearing both removes them (the next run writes new ones).

## 2. Pattern and fill

**Pattern** (`helper/generator/pattern.py`):
- **Placement:** black cells are placed one at a time, only where the app's rules still hold:
  - no two black cells next to each other;
  - every letter belongs to a word.
- **Weighting:** cutting a long run is favored, and leaving a 2-letter piece is discouraged.
- **Acceptance:** a pattern is kept only if it fits limits measured on 31 newspaper puzzles (see the settings table).

**Fill** (`helper/generator/fill.py`):
- **The search:** it always fills next the word place with the fewest candidates, and checks the crossing words ahead.
- **Candidates:** all matching answers, in random order; up to 30 are tried per word place.
- **Rules:** no answer appears twice in a puzzle.
- **Giving up:** a pattern is abandoned after 20,000 search steps (about 1 s) and a new pattern is tried. A pattern either fills within a few thousand steps or is stuck for good. Typically 3–6 patterns are tried; the safety limit is 60 s in total.

Measured on 20 puzzles: all filled; median 1.3 s, 90% within 6 s, slowest 8 s.

A **seed** makes a puzzle reproducible: the same seed and the same collection give the same grid and clues, on any computer (the step limit counts steps, not seconds). The seed is saved in the puzzle file (`generated.seed`) and in 👎 notes.

## 3. The clues

Every answer already has at least one real clue. `pick_clues` in `helper/generator/clues.py` chooses one at random when there are several. It avoids a clue containing `/` (the clue separator) or something the parser would read as a line label ("ב.", "3."), unless it is the answer's only clue.

The clues are laid out as the newspaper's definitions text (`אופקי:` / `א. … / …`, `אנכי:` / `1. … / …`). The app parses it exactly like an OCR'd puzzle.

**What to expect:** you'll meet answers and clues you've solved before. The more puzzles you solve and save, the larger the collection and the more varied the puzzles. Adding Wikipedia entries (section 1) widens it further.

## 4. Procedures

| Task | Steps |
|---|---|
| **First setup** (or a new computer) | copy `data/` from the old computer (the collection, with your edits, lives only there), or start fresh with `tools/build.sh` → `helper/startHint.sh` |
| **Generate a puzzle** | `helper/startHint.sh` → open http://127.0.0.1:8765 → 🎲 צור תשבץ (a few seconds) → Ctrl+S to keep it, including its solution. Hovering over a clue shows its source (תשבץ and the puzzle's date, ויקיפדיה, ויקינתונים and the category, נוסף ידנית), never a name that could give the answer away. **✚ חוצה**, the lightest aid, names a word of the other direction that crosses the selected clue ("נחצית עם ההגדרה השנייה בעמודה 7: …"): it tells where the word lies without giving a letter; each press names another, the ones you filled in most first. **📏** (after the active clue, the "📏 אורך" button, or Ctrl+I) reveals the answer's length and words, printed-crossword style after the clue: (4), (2,4), (2-6); the helper sends each clue's shape from the answer as written in the collection, and it's saved with the puzzle |
| **Check / reveal** | ✔ בדוק marks wrong cells in red · 🔤 גלה אות · 📖 גלה מילה (undoable) |
| **Drop a bad answer** | cursor on it → 👎 → confirm |
| **Add newly solved puzzles** | save them in ~/Insync/Crosswords → `tools/build.sh` (imports only the new ones; no restart needed) |
| **View, edit, add or delete pairs** | 📚 in the app (or http://127.0.0.1:8765/manage/collection.html) |
| **Pick items from Wikidata** | `python3 tools/wikidata-download.py` once (or 🛠 כלים) → 🧭 מועמדים in 📚 |
| **Add more Wikipedia entries** | `python3 tools/add-wikipedia.py [--count N] [--category …]` (no restart needed) |
| **Try generation without the app** | `python3 -m generator.pattern [seed]` prints a pattern · `python3 -m generator.fill [seed]` prints a filled grid · `PYTHONPATH=helper python3 -m generator.clues [seed]` prints answers and clues and saves `data/samples/seed-<n>.json`, loadable with Ctrl+O → ממיקום אחר |
| **Run the tests** | `python3 -m unittest discover -s tests` (about a minute; hint tests use a fake Claude) |
| **Keep your word choices** | commit `tools/unwanted-words` now and then; it's in git |

## 5. Settings

### Collection (`tools/build-collection.py`, `helper/generator/collection.py`)

| Setting | Default | Effect |
|---|---|---|
| `--puzzles` | `~/Insync/Crosswords` | Folder of solved puzzles |
| `--out` | `data/collection.tsv` | The collection |
| `--imported` | `data/imported-puzzles` | The list of imported puzzles |
| `--include-unfinished` | off | Also import puzzles with unsolved words (their solved words) |
| `ANSWER_RE` | 2–14 Hebrew letters | Answers kept |

### Wikipedia (`tools/add-wikipedia.py`, `helper/generator/wikipedia.py`)

| Setting | Default | Effect |
|---|---|---|
| `--count` | 200 | Entries picked per run |
| `--category` | מושגים ושמות עצם | Category in all_categorized.csv |
| `--batch` | 50 | Entries per Claude call |
| `--model` | `opus` (or `HINT_MODEL`) | Claude model |
| `--rank` | `fame` | `fame`: by sitelinks (cached in `data/wikipedia-fame.tsv`); `freq`: only words in the subtitle frequency list |
| `--min-len` | 3 | Shortest answer, in letters (down to 2) |
| `--max-len` | 7 | Longest answer, in letters |
| `--words` | 1 | Titles of up to this many words |
| `--refresh-fame` | off | Fetch every article's fame again |
| `--preview` | off | Into the waiting area (`data/wikipedia-preview.tsv`), to review in 🧭 |
| `ISRAEL_BONUS`, `BOT_WIKIS` | 2; ceb, war… | Fame bonus for a definition about Israel; wikis not counted |
| `MIN_LEN`, `MAX_LEN` | 3, 7 | Answer lengths picked |
| `MAX_CLUE_LEN` | 40 | Longest clue accepted |
| `docs/prompts/wikipedia.md` | | The prompt: rules for clues and for rejecting entries |

### Pattern (`helper/generator/pattern.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `NEWSPAPER_LIMITS['black']` | 26–34 | Black cells per grid |
| `NEWSPAPER_LIMITS['words']` | 42–54 | Words per puzzle |
| `NEWSPAPER_LIMITS['words_per_line']` | 1–4 | Words in each row and column |
| `NEWSPAPER_LIMITS['black_per_line']` | 1–5 | Black cells in each row and column |
| `NEWSPAPER_LIMITS['two_letter']` | 0–10 | 2-letter words |
| `NEWSPAPER_LIMITS['long']` | 0–6 | Words of 7+ letters |
| `NEWSPAPER_LIMITS['max_len']` | 10 | Longest word |
| `NEWSPAPER_LIMITS['undercrossed']` | 0–0 | Words with fewer than half their letters crossed by another word (hard to pin down: only the middle of ג?ז is crossed, and ראפ fits too). The newspaper has 4 in 2,340 words |
| `_cut_weight`: `- 6`, `0.15` | | How strongly runs over 6 letters get cut, and how strongly 2-letter pieces are avoided |

### Fill (`helper/generator/fill.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `fill(max_nodes=…)` | 20,000 | Search steps per pattern before trying a new one |
| `fill(breadth=…)` | 30 | Candidates tried per word place |
| `fill(noise=…)` | 15 | Random spread added to priorities (all collected answers have the same priority, so this just shuffles) |
| `FULL_DRAW` | 5,000 | Up to this many candidates, all are shuffled; above it (a larger collection later), only the first ones by priority |
| `generate_filled(time_limit=…)` | 60 s | Safety limit before giving up |

### Helper (`helper/hint-server.py`), applies after a helper restart

| Setting | Default | Effect |
|---|---|---|
| `HINT_MODEL` (environment variable) | `opus` | Claude model for 💡 hints (generation uses no AI) |
| `HINT_PORT` (environment variable) | 8765 | Helper port. The app always calls 8765; other ports are for testing. |
| `HINT_ORIGINS` (environment variable) | | Extra allowed page origins, comma-separated |

## 6. Files

| File | Role | In git |
|---|---|---|
| `tools/build-collection.py`, `tools/build.sh` | import new solved puzzles | yes |
| `tools/blocked-words`, `tools/unwanted-words` | words left out | yes |
| `helper/generator/collection.py` | reads solved puzzles; reads and writes the collection | yes |
| `tools/add-wikipedia.py`, `helper/generator/wikipedia.py` | add Wikipedia entries with Claude-shortened clues | yes |
| `helper/generator/pattern.py` | black-cell patterns | yes |
| `helper/generator/fill.py` | answer index + grid filler | yes |
| `helper/generator/clues.py` | picks clues, definitions text | yes |
| `helper/generator/blocklists.py` | reads and appends the two lists | yes |
| `helper/generator/claude_cli.py` | runs `claude -p` (for 💡 hints, prepared hints, Wikipedia clues and 🧩 suggestions) | yes |
| `manage/collection.html`, `manage/collection.js` | the collection editor (📚) | yes |
| `tools/tools.html`, `tools/tools.js` | running the import of solved puzzles, add-wikipedia, write-hints, review-answers and the Wikidata download from the browser, and the 📊 answer-lengths report (🛠) | yes |
| `manage/candidates.html`, `manage/candidates.js`, `helper/generator/wikidata.py`, `tools/wikidata-download.py` | picking candidates from Wikidata and Wikipedia (🧭) | yes |
| `tools/review-answers.py`, `helper/generator/review.py` | spelling suggestions for the editor | yes |
| `tools/answer-lengths.py`, `helper/generator/lengths.py` | answer lengths, desired against actual (📊 on the tools page) | yes |
| `docs/prompts/wikipedia.md` | the prompt for Wikipedia clues | yes |
| `helper/generator/hints.py`, `tools/write-hints.py`, `docs/prompts/hints.md` | prepared 💡 hints for generated puzzles, and their prompt | yes |
| `helper/generator/expand.py` | 🧩 more answers for category clues (Claude + Wikipedia check) | yes |
| `helper/hint-server.py` | helper: `/hint`, `/generate`, `/unwanted`, `/collection`, and serves the app | yes |
| `tests/` | unit and endpoint tests | yes |
| `data/collection.tsv` | the collection | **no** |
| `data/imported-puzzles` | puzzles already imported, skipped by later imports | **no** |
| `data/wikipedia-skipped.tsv` | Wikipedia entries rejected, never picked again | **no** |
| `data/wikipedia-preview.tsv` | Wikipedia entries waiting for review in 🧭 (`--preview`), and the ones rejected there | **no** |
| `data/hints.tsv` | prepared hints per pair | **no** |
| `data/length-demand.json` | the slot lengths of 300 generated grids, cached for 📊 (counted again when the grid rules change) | **no** |
| `data/expand-done.tsv` | clues marked visited in the 🧩 list | **no** |
| `data/wikidata-candidates.tsv`, `data/wikidata-rejected.tsv` | Wikidata items with their fame; items rejected in 🧭 | **no** |
| `data/he_freq_50k.txt` | subtitle frequency list, used for spelling suggestions (and `add-wikipedia.py --rank freq`) | **no** |
| `data/wikipedia-fame.tsv` | every Hebrew Wikipedia article's sitelinks (from QLever), for ranking by fame | **no** |
| `data/answer-suggestions.tsv`, `data/answer-suggestions-dismissed.tsv` | open and dismissed spelling suggestions | **no** |
| `data/written-titles.tsv`, `data/plain-titles.txt`, `data/split-counts.tsv` | Wikipedia/Wiktionary titles and phrase counts for the suggestions | **no** |
| `data/samples/` | puzzles from `PYTHONPATH=helper python3 -m generator.clues` | **no** |
