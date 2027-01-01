# Blank Crossword Scratchpad

A Hebrew-language web app for solving blank crossword puzzles. Definitions are published in a newsletter as screenshots — this tool provides a digital scratchpad to work through the puzzle alongside the clues.

## Architecture

The repository has four parts:

- `puzzle/`: the puzzle itself, published on GitHub Pages (for anyone).
- `manage/`: data management (📚 the collection editor, 🧭 Wikidata candidates); local only.
- `tools/`: the tool scripts and the 🛠 tools page that runs them; local only.
- `helper/`: the local helper (`hint-server.py`, started with `helper/startHint.sh`) and the Python `generator/` package, shared by the three.

The puzzle is a purely static web app — three files, no build step, no server (the helper adds 💡 and 🎲 when it runs):

| File | Purpose |
|------|---------|
| `puzzle/index.html` | Page structure and Tesseract.js CDN import |
| `puzzle/style.css` | Layout, grid styling, and visual states |
| `puzzle/app.js` | Grid logic, keyboard handling, and OCR integration |

## Layout

The window is split into three side-by-side columns (RTL, right to left):

```
┌────────────────────┬────────────────────┬──────────────────────┐
│  Crossword (left)  │ Definitions (mid)  │  Newspaper (right)   │
│                    │                    │                      │
│   1  2  3 ... 12   │ [📋 רשימה|✏️ טקסט] │  📰 Embedded page    │
│ א [ ][ ][ ]   [ ]  │ אופקי              │                      │
│ ...                │  א. … / …          │                      │
│ ל [ ][ ][ ]   [ ]  │ אנכי               │                      │
│                    │  1. … / …          │                      │
│ Mode: שורה ↔  ⌨️    │                    │ [🔍 Extract][🎲 New] │
│                    │                    │                      │
└────────────────────┴────────────────────┴──────────────────────┘
```

- **Newspaper** (right, widest flexible column) — embedded newspaper page, the OCR button and 🎲 (a new generated puzzle, see below).
- **Definitions** (middle, flexible) — parsed definitions list, or the raw OCR text for corrections. Shows a hint until text is extracted or a puzzle is loaded.
- **Crossword grid** (left) — 12×12 interactive grid, mode indicator, ⌨️ (the list of shortcut keys), and links that open Google Maps 🗺️, the Milon Online dictionary 📘 and Hebrew Wikipedia 🌐 in a new tab. Save, load, folder, undo and clean are keys, not buttons.

### Resizable columns

- Two **drag handles** sit between the columns. Dragging sets the width of the newspaper / definitions column (arrow keys work on a focused handle; double-click resets to the default). Widths are remembered per browser (`localStorage`).
- The crossword column takes the remaining width. Its **cell size adapts** (26–44px, `--cell`) to fit both the column width and the window height, so on narrow or short screens (e.g. 1920×1080 at 125–150% scaling) the newspaper can be made wide enough for the definitions.
- Defaults: the crossword gets the width it can use at the height-limited cell size; the rest is split 60/40 between newspaper and definitions. If the window is too small for the saved widths, they shrink temporarily (saved values are kept).

## Crossword Grid

- **12×12 cells**, Hebrew language, RTL direction.
- **Row labels**: Hebrew letters א (Alef) through ל (Lamed), displayed on the right side of each row.
- **Column numbers**: 1 through 12, displayed on top, ordered right-to-left.
- **Input**: Cells accept only Hebrew letters (א–ת, including final forms).
- **End of word**: Typing a dot (`.`) marks the cell with a **black circle** (60% of cell size) to denote a word boundary.

## Navigation & Interaction

| Action | Behavior |
|--------|----------|
| **Type a Hebrew letter** | Fills the cell and auto-advances the cursor |
| **Type a dot (`.`)** | Marks the cell as end-of-word (black circle), advances cursor |
| **Space bar** | Toggles between row mode (↔) and column mode (↕) — except on a locked cell (see below) |
| **Click a cell** | Moves the cursor there; a cell whose word can only run one way switches the mode to it |
| **Arrow keys** | Move the cursor in the corresponding direction; a cell whose word can only run one way switches the mode to it |
| **Backspace** | Clears the current cell, or retreats and clears if already empty |
| **Delete** | Clears the current cell without moving |
| **Tab / Shift+Tab** | Advance / retreat the cursor |
| **Ctrl+Z** | Undo the last grid change (letter, black cell, deletion, cleaning); the cursor and mode return to where it was made |
| **Ctrl+Y** / **Ctrl+Shift+Z** | Redo |
| **Ctrl+Delete** | Clear all letters and black cells (the definitions stay); undoable |
| **Ctrl+S** / **Ctrl+O** / **Ctrl+Shift+O** | Save / load / choose the save folder (see *Save / Load*) |
| **`?`** or **⌨️** | Shows the list of shortcut keys |

Ctrl shortcuts go by the physical key, so they work on a Hebrew keyboard layout too (other Ctrl/Cmd shortcuts are left to the browser and never type a letter). Undo/redo work in the grid only (the text editor keeps its own); Ctrl+Delete doesn't fire in the text editor; no shortcut fires while a dialog is open. The history keeps the last 500 changes; loading a puzzle starts a fresh history.

### Cursor auto-advance

- **Row mode**: After entering a letter, the cursor moves **left** (next column in reading order).
- **Column mode**: After entering a letter, the cursor moves **down** (next row).

### Visual feedback

- The active row (in row mode) or column (in column mode) is highlighted with a **light blue shadow bar**.
- The focused cell has a **blue inset border**.
- A **mode indicator** below the grid shows the current mode — blue for row, green for column.
- **One-way cells:** a cell with black cells (or the border) on both sides in one direction can't be in a word that way. Moving onto it by click or arrow key switches to the other mode, and the mode is locked there (🔒 on the indicator; Space just shakes it). Typing (auto-advance) doesn't switch the mode.

## Definitions Panel

### Embedded source page

- An `<iframe>` (`#source-frame`) shows the Israel Hayom digital edition, where the definitions are published.
- Navigate/zoom inside it until the definitions are visible.

### OCR text extraction

- Powered by **Tesseract.js** (runs entirely in the browser, no server required).
- Clicking **"🔍 חלץ טקסט"** captures the current tab (Screen Capture API), crops it to the source frame, and extracts Hebrew text (~5–15 seconds).
- The frame is cross-origin, so its pixels can't be read directly — tab capture is the only way. The browser asks for permission on first use; the stream is kept open so later extractions don't re-prompt.
- Before OCR the captured image is upscaled to ~3 pixels per CSS pixel (which helps with small text when the newspaper is zoomed out), turned to grayscale with its contrast stretched, and given a white border; Tesseract uses its most accurate Hebrew model, `tessdata_best`. On a real issue this read 97.8% of the clues exactly, against 84.8% before (2×, color, the default `best_int` model).
- **OCR lab** (`tools/ocr-lab/`): a separate page for comparing preprocessing, models and post-OCR correction on a screenshot of the definitions, against the corrected clues of a saved puzzle. Serve the project folder (`python3 -m http.server 8000 --bind 127.0.0.1`) and open http://127.0.0.1:8000/tools/ocr-lab/. The post-OCR correction it offers (dictionary + look-alike letters) made real results worse, so the app doesn't use it.
- The extracted text appears in an **editable area** below, allowing manual correction of OCR errors.
- Requires internet on first use to download the Hebrew model (3.7 MB, cached by the browser afterward).

### Definitions list

`puzzle/definitions.js` parses the OCR text into horizontal entries (rows א–ל, under `אופקי:`) and vertical entries (columns 1–12, under `אנכי:`); within an entry, clues are separated by `/`, in the order the words appear (right-to-left / top-to-bottom).

- OCR is noisy (`ה` for `ד.`, `ב,` / `ו:` / `-` for labels, `1.` for `11.`, `4` for `8`, missing commas, `אנבי` for `אנכי`), so the parser collects every plausible marker per label, scores clean ones above garbled ones, and picks the best-scoring sequence in label order. On all saved puzzles it recovers every entry with the correct number of clues.
- A **📋 רשימה / ✏️ טקסט** toggle switches between the parsed list and the raw editable text; editing the text re-parses it. Unrecognized labels are flagged in red.
- **Fixing OCR errors from the list** (the parser keeps each clue's position in the OCR text):
  - **A wrong letter in a clue** (e.g. `ד`/`ר`): double-click the clue to edit it in place. Enter (or clicking elsewhere) writes the fix into the OCR text and re-parses; Esc cancels. Typing `/` splits a clue into two.
  - **A line that wasn't recognized** (red): double-click it to open the text view with the stretch between the neighbouring recognized lines selected. Its label is misread somewhere in there (e.g. `ר.` for `ד.`); fix it, and the list picks it up.
  - Double-clicking a line's **label** opens the text view with that line selected (useful when a line is recognized but split in the wrong place).
- The entry for the cursor's row (row mode) or column (column mode) is highlighted, and the clue for the word under the cursor is bolded — when it is certain (see *Words and clues* below).
- Clicking an entry jumps to the start of its row/column.
- **Answers for the collection** (newspaper puzzles): **Ctrl+E**, or the ✍️ shown after the active clue (the bold one: the cursor's word, or a clue clicked in the list), opens a dialog with the grid's answer and a field for the answers that go into the collection instead, separated by commas. Use it for the answer as written (a fuller spelling than the grid has room for: אקורל → אקוורל; two words: קב ונקי; a geresh: ג'מייקה), or for more answers to the same clue (אבירם, דתן, קורח). The answers are kept as written, as the collection keeps them; a bare grid form gets its final letter. "כמו בתשבץ" goes back to the grid's answer. Set answers aren't shown in the list (the dialog shows them); they are saved as the word's `answers` in the file (kept per line and clue text).

## Hints (💡)

A **💡 רמז** button (bottom of the definitions column) gives a hint for the **target clue**: the clue clicked in the definitions list, or else the word under the cursor. Clicking a clue selects it (bold) and moves the cursor to its row/column, so any clue — e.g. the last one in a line — can be asked about before its black cells are marked. The selection stays while the cursor stays in that line. Each click on 💡 goes one level deeper — the grid itself is never changed:

1. **Nudge** — a hint without the answer (category, spelling convention, "full name", …).
2. **Letter** — the letter of the cell under the cursor; if the word's position isn't known yet, its first letter and length.
3. **Answer** — the full answer with its confidence, plus alternatives.

**Words and clues.** A line's blocks of non-black cells (2+ cells) hold its words in order, one clue per word. Until every black cell is marked, the app doesn't assume block k holds clue k: a block holds at most as many words as fit with a black cell between them where a cell can be black (empty, not next to a black cell, allowed by the rules below — `maxWordsIn`; a block filled with letters holds exactly one), and it may hold none if the rules below allow it to be only black cells and lone letters (`canBeWordless`). From these bounds it works out which clues each block can hold (`runClueRanges`). The cursor's clue is bolded only when certain: the cursor is in a block holding one known word, within 2 cells of a block's start (its first word) or end (its last word), or every possible placement of some clue (see below) covers the cursor's cell. A hint's clue is located in a block the same way; if no single block is certain, the hint uses the clue alone. If a line contradicts the rules (e.g. a clue missing from the OCR text), the app falls back to "a block without two adjacent letters may hold no word".

**Lines that break the rules** get their label shown in red, in the grid header and in the definitions list; the tooltip says why (`lineProblem`): two adjacent black cells, a letter boxed in on all four sides (it belongs to no word), more blocks that must hold a word than the line has clues (a wrong cell, or a clue missing from the OCR text), or no room for all its clues. On the solved puzzles, complete and in solving-like partial states, no correct line was ever flagged (17,112 lines checked).

Even within its block, a word may not fill every cell: next to the edge of the grid, or next to a marked black cell, there may be black cells nobody has marked yet. The app works out every possible placement of the word (`wordPlacements` in app.js) from two rules of these puzzles, which hold in every saved puzzle:
- **No two black cells are adjacent**, horizontally or vertically. So the cells left over beside a shorter word alternate black / letter, starting with a black cell next to the word — and, next to a marked black cell, ending with a letter (so a word starts 0, 2, 4… cells after a marked black cell). A left-over black cell can't hold a typed letter or touch a black cell in the crossing line.
- **Every letter belongs to a word.** A left-over letter stands alone in this line, so it must belong to the crossing word: it can't have black cells (or the border) on both crossing sides. Likewise a cell can't be black if that would box in a neighbouring letter (black or border on all four sides).

The app trims cells no placement can use, and sends which end is certain (`anchor`: `both`, `start`, `end` or `none`) and the **possible lengths** (e.g. "3 or 4 letters"). The AI and the candidate filter both use them. At the second level, the hint gives the letter in the cursor cell only when the answer's position makes it certain; otherwise it gives the first letter and the length.

Tested on the solved saved puzzles: in a solving-like simulation (random words solved: their letters and the black cells at their ends marked; 30 rounds per puzzle), the bolded clue was never wrong (known for 89% of cursor cells), a hint's block was never wrong (known for 97% of clues), and the true placement was always among the possible ones. On complete grids the clue mapping is block k = clue k, as before. The price of not assuming anything: with every black cell marked but no letters typed, 48% of words have a single placement (about 2 possible lengths on average); typed letters narrow it.

How it works:
- The app sends the clue and, when the word's cells are known, its **letter pattern** (letters already entered, `_` for empty; empty = unknown) to a **local helper**, `helper/hint-server.py`, which runs `claude -p` (Claude Code, non-interactive, using this PC's Claude Code login) with no tools and a fixed JSON output schema. It returns up to 8 ranked candidates and a nudge.
- When the pattern is known, the app keeps only candidates that **fit the letters already in the grid** and one of the word's possible placements (exact, or one of the possible lengths at a line edge). If none fits, it asks again with the new letters, and says so if still nothing fits.
- One Claude call per word (~5–10 s, ≈2¢); further levels and repeated requests are instant (cached).
- The helper's console prints each prompt sent (the per-word message; the fixed instructions are `SYSTEM_PROMPT` in `helper/hint-server.py`) and the candidates returned, for research.

Running the helper (on each PC that should give hints; requires Claude Code installed and logged in):

```bash
helper/startHint.sh                # easiest: starts the helper and opens the app
helper/startHint.sh --no-browser   # starts the helper only (open the app yourself when needed)
python3 helper/hint-server.py        # or by hand: leave it running, then open http://127.0.0.1:8765
```

What `helper/startHint.sh` does:
1. If the helper is already running (it answers `/health`), it just opens http://127.0.0.1:8765 in the browser (with `--no-browser`: it only says so).
2. Otherwise it opens that address after a second (skipped with `--no-browser`) and runs `helper/hint-server.py` in the foreground, so Ctrl+C (or closing the terminal) stops the helper.

Which version of the app runs:
- **http://127.0.0.1:8765 is the local copy**: the helper serves `puzzle/index.html`, `puzzle/app.js`, `puzzle/definitions.js` and `puzzle/style.css` from its own folder (this repo, uncached). Local edits show up on a plain reload, even before they are committed; checking out another commit serves that version. Use this address instead of double-clicking `puzzle/index.html`: a page opened as a file has a `null` origin, which the helper refuses (sandboxed frames on any website share that origin, so allowing it would let any site use the helper).
- **https://elinahmani-bit.github.io/BlankCrossword/ is the pushed version.** It can use the helper too, while the helper runs on the same PC.
- The browser keeps remembered settings (save folder, column widths) per address, so they are set once for each.

Security: the helper listens on 127.0.0.1 only, accepts requests only from the app's origins (`https://elinahmani-bit.github.io`, `http://localhost:8000`; more via `HINT_ORIGINS`), accepts only a validated clue + pattern or a generate request (at most a seed), never a free-form prompt, and runs Claude with no tools and no saved session. Chrome may ask once to allow the page to access devices on the local network.

## New puzzles (🎲 צור תשבץ)

The helper can also build a whole new puzzle (how it works, procedures and settings: [GENERATOR-GUIDE.md](GENERATOR-GUIDE.md); design and results: [GENERATOR-PLAN.md](GENERATOR-PLAN.md)):

- **🎲 צור תשבץ** (next to 🔍 חלץ טקסט) asks the helper (`POST /generate`). It usually takes a few seconds (rarely up to ~15), shown as a seconds counter on the button and in the status line.
  - The helper chooses a black-cell pattern shaped like the newspaper's and fills it with answers from the **collection** (`data/collection.tsv`: your solved puzzles, imported once each by `python3 tools/build-collection.py`, plus Wikipedia entries and your own edits).
  - Each answer gets one of its real clues from the collection. There is no AI and no cost.
- **What arrives:** the clues as definitions text, in the newspaper's layout, plus the solution. The grid starts empty, like a newspaper puzzle, and everything else (hints, 🔍, undo, save) works as usual.
- **Asking first:** if a puzzle or definitions are on the screen, a dialog asks before replacing them.
- **File name:** Save then suggests `generated-<date>-<seed>.json`, so the previous puzzle's file isn't overwritten by accident.
- **Errors:** if the helper isn't running (or the collection is missing), the status line says so.
- **One at a time:** the helper generates one puzzle at a time. A second request gets "already generating".
- **📚 The collection editor** (next to 🎲) opens `manage/collection.html` in a new tab, to view, search, edit, add and delete answer/clue pairs (see GENERATOR-GUIDE.md).

### Solving aids (generated puzzles only)

A row of buttons appears under the grid when the puzzle has a solution. Newspaper puzzles don't have one, so the row is hidden for them.

- **✔ בדוק** compares the grid with the solution:
  - wrong letters, and black cells where a letter belongs (or a letter where a black cell belongs), are marked in red;
  - the status line counts the wrong cells and the letters still missing;
  - black cells you haven't marked don't count as missing. When every letter is right: 🎉.
- **🔤 גלה אות** reveals the cursor's cell (a letter, or "זה תא שחור").
- **📖 גלה מילה** reveals the word under the cursor, in the current mode, including the black cells at its ends. On a cell with no word that way, it reveals the other direction's word and switches the mode.
- Revealed cells are purple. Each reveal is one undo step (Ctrl+Z).
- A red or purple mark disappears as soon as its cell changes. Marks aren't saved in the file.
- **👎** marks the answer under the cursor as a word that doesn't belong in a puzzle (odd, archaic, non-standard).
  - A dialog shows the word first; its last letter is shown in final form.
  - The helper then adds it to `tools/unwanted-words`, with the date and the puzzle's seed as a note, and drops it from the loaded word list.
  - Later puzzles leave it out right away, with no rebuild or restart.
  - To bring a word back, delete its line from the file and restart the helper.



Puzzles are stored as JSON files in a folder the user chooses — intended to be a **locally synced cloud folder** such as `~/Insync/Crosswords`.

- **Ctrl+Shift+O** — pick the folder (File System Access API). The handle is kept in IndexedDB, so it is remembered across sessions; Chrome may ask to re-confirm access once per session.
- **Ctrl+S** — dialog asking for a file name (defaults to the last used name, or today's date). Warns before overwriting.
- **Ctrl+O** — lists the `.json` files in the folder, newest first; "ממיקום אחר…" opens any file.
- Browsers without the API (Firefox, Safari) fall back to download / file upload.
- Do **not** pick a GNOME Online Accounts (GVFS) mount: its rename semantics are unreliable and can rename unrelated files.
- **Local save (for everyone, no file or server):** the current puzzle is also kept in the browser's `localStorage` (`crossword.localSave`): the grid, clues and answers as in a file, plus the file name, cursor and direction. It's written every 3 seconds when something changed and when the page is hidden or left, and restored on the next visit ("💾 ממשיכים מהשמירה בדפדפן"). One puzzle per browser and address: starting another (🎲, 🔍, loading a file) replaces it, so a puzzle worth keeping still needs Ctrl+S. The "no folder chosen" note no longer shows at startup, since a visitor needs no folder.

### File format (version 2)

```json
{
  "version": 2,
  "horizontal": [{ "label": "א", "words": [{ "clue": "עיר בצרפת, ליד מון בלאן", "answer": "שמוני", "cells": "2-6" }] }],
  "vertical":   [{ "label": "1", "words": [{ "clue": "כינוי לנילוס", "answer": "שחור", "cells": "ב-ה" }] }],
  "grid": [".שמוני.אסהי.", "..."],
  "definitions": "<raw OCR text>"
}
```

- `horizontal` / `vertical` list each row (א–ל) / column (1–12) with its words: the k-th word (run of 2+ cells between end-of-word cells) is paired with the k-th clue. Answers are in Hebrew reading order — a row's word starts at its rightmost cell, a column's at its top cell. `cells` gives column numbers (rows) or row letters (columns). Unmatched clues get an empty answer; unmatched words an empty clue.
- `grid` has one string per row, column 1 first (so it reads right-to-left like the board); `.` = end-of-word cell, `_` = empty cell.
- On load, **`grid` and `definitions` are the source of truth**; the word lists are derived on save for reading. Version-1 files (`{ definitions, grid: [[cell, ...]] }`) still load.
- Generated puzzles also have `"solution"` (12 strings like `grid`, letters and `.`, no empty cells) and `"generated": { "seed", "date" }`. They are kept when the puzzle is saved and loaded again, and are absent in newspaper puzzles.

## Deployment

Hosted on GitHub Pages from `main`. The puzzle is in `puzzle/`; the root `index.html` only forwards to it, so the site's old address keeps working. Pages serves assets with `max-age=600`, so `puzzle/index.html` links them with a cache-busting version: `style.css?v=<hash>` and `app.js?v=<hash>`, where `<hash>` is the first 8 hex chars of the file's `sha1sum`. **Whenever `puzzle/app.js` or `puzzle/style.css` changes, update its `?v=` in `puzzle/index.html` in the same commit** (done manually — there is no hook):

```bash
cd puzzle && for f in app.js style.css definitions.js; do v=$(sha1sum $f | cut -c1-8); sed -i -E "s#(\"$f)(\?v=[0-9a-f]+)?\"#\1?v=$v\"#" index.html; done
```

The app is a static site (HTML + CSS + JS) and can be hosted on any free static hosting provider:

- **Netlify** — drag & drop at [app.netlify.com/drop](https://app.netlify.com/drop)
- **GitHub Pages** — push to a repo, enable Pages in Settings
- **Vercel** / **Cloudflare Pages** — connect a GitHub repo
