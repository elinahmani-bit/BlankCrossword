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

The window is split into two side-by-side panels:

```
┌──────────────────────────┬─────────────────────────┐
│   Definitions (Right)    │   Crossword Grid (Left)  │
│                          │                          │
│   📰 Embedded newspaper  │      1  2  3 ... 12     │
│                          │   א [ ][ ][ ]   [ ]     │
│   [🔍 Extract Text]     │   ב [ ][ ][ ]   [ ]     │
│                          │   ...                    │
│   Extracted text         │   ל [ ][ ][ ]   [ ]     │
│   (editable)             │                          │
│                          │   Mode: שורה ↔           │
└──────────────────────────┴─────────────────────────┘
```

- **Definitions panel** (right, 700px) — embedded newspaper page, extract text via OCR.
- **Crossword grid** (left) — 12×12 interactive grid.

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
- The extracted text appears in an **editable area** below, allowing manual correction of OCR errors.
- Requires internet on first use to download Hebrew language data (~2MB, cached afterward).

## Save / Load

Puzzles are stored as JSON files (`{definitions, grid}`, `.` = end-of-word cell) in a folder the user chooses — intended to be a **locally synced cloud folder** such as `~/Insync/Crosswords`.

- **📁 תיקייה** — pick the folder (File System Access API). The handle is kept in IndexedDB, so it is remembered across sessions; Chrome may ask to re-confirm access once per session.
- **💾 שמור** — dialog asking for a file name (defaults to the last used name, or today's date). Warns before overwriting.
- **📂 טען** — lists the `.json` files in the folder, newest first; "ממיקום אחר…" opens any file.
- Browsers without the API (Firefox, Safari) fall back to download / file upload.
- Do **not** pick a GNOME Online Accounts (GVFS) mount: its rename semantics are unreliable and can rename unrelated files.

## Deployment

Hosted on GitHub Pages from `main`. Pages serves assets with `max-age=600`, so `index.html` links them with a cache-busting version: `style.css?v=<hash>` and `app.js?v=<hash>`, where `<hash>` is the first 8 hex chars of the file's `sha1sum`. **Whenever `app.js` or `style.css` changes, update its `?v=` in `index.html` in the same commit** (done manually — there is no hook):

```bash
for f in app.js style.css; do v=$(sha1sum $f | cut -c1-8); sed -i -E "s#(\"$f)(\?v=[0-9a-f]+)?\"#\1?v=$v\"#" index.html; done
```

The app is a static site (HTML + CSS + JS) and can be hosted on any free static hosting provider:

- **Netlify** — drag & drop at [app.netlify.com/drop](https://app.netlify.com/drop)
- **GitHub Pages** — push to a repo, enable Pages in Settings
- **Vercel** / **Cloudflare Pages** — connect a GitHub repo
