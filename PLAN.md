# Blank Crossword Scratchpad

A Hebrew-language web app for solving blank crossword puzzles. Definitions are published in a newsletter as screenshots — this tool provides a digital scratchpad to work through the puzzle alongside the clues.

## Architecture

A purely static web app — three files, no build step, no server:

| File | Purpose |
|------|---------|
| `index.html` | Page structure and Tesseract.js CDN import |
| `style.css` | Layout, grid styling, and visual states |
| `app.js` | Grid logic, keyboard handling, and OCR integration |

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
│ Mode: שורה ↔       │                    │  [🔍 Extract Text]   │
│ 💾 📂 📁           │                    │                      │
└────────────────────┴────────────────────┴──────────────────────┘
```

- **Newspaper** (right, widest flexible column) — embedded newspaper page and the OCR button.
- **Definitions** (middle, flexible) — parsed definitions list, or the raw OCR text for corrections. Shows a hint until text is extracted or a puzzle is loaded.
- **Crossword grid** (left) — 12×12 interactive grid, mode indicator, Save/Load.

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
| **Space bar** | Toggles between row mode (↔) and column mode (↕) |
| **Arrow keys** | Move the cursor in the corresponding direction |
| **Backspace** | Clears the current cell, or retreats and clears if already empty |
| **Delete** | Clears the current cell without moving |
| **Tab / Shift+Tab** | Advance / retreat the cursor |

### Cursor auto-advance

- **Row mode**: After entering a letter, the cursor moves **left** (next column in reading order).
- **Column mode**: After entering a letter, the cursor moves **down** (next row).

### Visual feedback

- The active row (in row mode) or column (in column mode) is highlighted with a **light blue shadow bar**.
- The focused cell has a **blue inset border**.
- A **mode indicator** below the grid shows the current mode — blue for row, green for column.

## Definitions Panel

### Embedded source page

- An `<iframe>` (`#source-frame`) shows the Israel Hayom digital edition, where the definitions are published.
- Navigate/zoom inside it until the definitions are visible.

### OCR text extraction

- Powered by **Tesseract.js** (runs entirely in the browser, no server required).
- Clicking **"🔍 חלץ טקסט"** captures the current tab (Screen Capture API), crops it to the source frame, and extracts Hebrew text (~5–15 seconds).
- The frame is cross-origin, so its pixels can't be read directly — tab capture is the only way. The browser asks for permission on first use; the stream is kept open so later extractions don't re-prompt.
- The captured image is upscaled to ~2 pixels per CSS pixel before OCR (no-op on 2× displays), which helps with small text when the newspaper is zoomed out.
- The extracted text appears in an **editable area** below, allowing manual correction of OCR errors.
- Requires internet on first use to download Hebrew language data (~2MB, cached afterward).

### Definitions list

`definitions.js` parses the OCR text into horizontal entries (rows א–ל, under `אופקי:`) and vertical entries (columns 1–12, under `אנכי:`); within an entry, clues are separated by `/`, in the order the words appear (right-to-left / top-to-bottom).

- OCR is noisy (`ה` for `ד.`, `ב,` / `ו:` / `-` for labels, `1.` for `11.`, `4` for `8`, missing commas, `אנבי` for `אנכי`), so the parser collects every plausible marker per label, scores clean ones above garbled ones, and picks the best-scoring sequence in label order. On all saved puzzles it recovers every entry with the correct number of clues.
- A **📋 רשימה / ✏️ טקסט** toggle switches between the parsed list and the raw editable text; editing the text re-parses it. Unrecognized labels are flagged in red.
- The entry for the cursor's row (row mode) or column (column mode) is highlighted, and the clue for the word under the cursor is bolded — the word index is counted from the end-of-word cells already marked in that line (runs of 1 cell are not words).
- Clicking an entry jumps to the start of its row/column.

## Save / Load

Puzzles are stored as JSON files in a folder the user chooses — intended to be a **locally synced cloud folder** such as `~/Insync/Crosswords`.

- **📁 תיקייה** — pick the folder (File System Access API). The handle is kept in IndexedDB, so it is remembered across sessions; Chrome may ask to re-confirm access once per session.
- **💾 שמור** — dialog asking for a file name (defaults to the last used name, or today's date). Warns before overwriting.
- **📂 טען** — lists the `.json` files in the folder, newest first; "ממיקום אחר…" opens any file.
- Browsers without the API (Firefox, Safari) fall back to download / file upload.
- Do **not** pick a GNOME Online Accounts (GVFS) mount: its rename semantics are unreliable and can rename unrelated files.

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

## Deployment

Hosted on GitHub Pages from `main`. Pages serves assets with `max-age=600`, so `index.html` links them with a cache-busting version: `style.css?v=<hash>` and `app.js?v=<hash>`, where `<hash>` is the first 8 hex chars of the file's `sha1sum`. **Whenever `app.js` or `style.css` changes, update its `?v=` in `index.html` in the same commit** (done manually — there is no hook):

```bash
for f in app.js style.css; do v=$(sha1sum $f | cut -c1-8); sed -i -E "s#(\"$f)(\?v=[0-9a-f]+)?\"#\1?v=$v\"#" index.html; done
```

The app is a static site (HTML + CSS + JS) and can be hosted on any free static hosting provider:

- **Netlify** — drag & drop at [app.netlify.com/drop](https://app.netlify.com/drop)
- **GitHub Pages** — push to a repo, enable Pages in Settings
- **Vercel** / **Cloudflare Pages** — connect a GitHub repo
