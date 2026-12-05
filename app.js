// ===== Constants =====
const ROWS = 12;
const COLS = 12;
const HEBREW_LABELS = 'אבגדהוזחטיכל'.split('');

// ===== State =====
let currentRow = 0;
let currentCol = 0;
let mode = 'row'; // 'row' or 'col'
const grid = []; // 2D array of cell DOM elements

// ===== Initialization =====
document.addEventListener('DOMContentLoaded', () => {
  createGrid();
  setupOCR();
  setupSaveLoad();
  setupDefinitions();
  setupLayout();
  setupHints();
  focusCell(0, 0);
});

// ===== Grid Creation =====
function createGrid() {
  const table = document.getElementById('crossword-grid');

  // Column header row
  const headerRow = document.createElement('tr');
  const corner = document.createElement('th');
  corner.className = 'corner';
  headerRow.appendChild(corner);

  for (let c = 0; c < COLS; c++) {
    const th = document.createElement('th');
    th.className = 'col-header';
    th.textContent = c + 1;
    headerRow.appendChild(th);
  }
  table.appendChild(headerRow);

  // Data rows
  for (let r = 0; r < ROWS; r++) {
    grid[r] = [];
    const tr = document.createElement('tr');

    // Row header (Hebrew letter)
    const rowHeader = document.createElement('th');
    rowHeader.className = 'row-header';
    rowHeader.textContent = HEBREW_LABELS[r];
    tr.appendChild(rowHeader);

    // Cells
    for (let c = 0; c < COLS; c++) {
      const td = document.createElement('td');
      const cell = document.createElement('div');
      cell.className = 'cell';
      cell.tabIndex = 0;
      cell.dataset.row = r;
      cell.dataset.col = c;

      cell.addEventListener('mousedown', (e) => {
        e.preventDefault();
        currentRow = r;
        currentCol = c;
        cell.focus();
        updateHighlight();
      });

      cell.addEventListener('keydown', handleKeyDown);

      td.appendChild(cell);
      tr.appendChild(td);
      grid[r][c] = cell;
    }

    table.appendChild(tr);
  }
}

// ===== Keyboard Handling =====
function handleKeyDown(e) {
  const cell = grid[currentRow][currentCol];

  // Hebrew letter input (א-ת; final forms are stored as regular letters,
  // as crosswords write them: ם→מ, ן→נ, ץ→צ, ף→פ, ך→כ)
  if (isHebrewLetter(e.key)) {
    e.preventDefault();
    cell.textContent = normalizeHebrew(e.key);
    cell.classList.remove('black');
    advanceCursor();
    return;
  }

  // Dot → black cell
  if (e.key === '.') {
    e.preventDefault();
    cell.textContent = '';
    cell.classList.add('black');
    advanceCursor();
    return;
  }

  // Space → toggle mode
  if (e.key === ' ') {
    e.preventDefault();
    toggleMode();
    return;
  }

  // Backspace → clear or retreat
  if (e.key === 'Backspace') {
    e.preventDefault();
    if (cell.textContent || cell.classList.contains('black')) {
      cell.textContent = '';
      cell.classList.remove('black');
    } else {
      retreatCursor();
      const prevCell = grid[currentRow][currentCol];
      prevCell.textContent = '';
      prevCell.classList.remove('black');
    }
    updateActiveDefinition();
    return;
  }

  // Delete → clear current cell
  if (e.key === 'Delete') {
    e.preventDefault();
    cell.textContent = '';
    cell.classList.remove('black');
    updateActiveDefinition();
    return;
  }

  // Arrow keys navigation
  if (e.key === 'ArrowRight') {
    e.preventDefault();
    if (currentCol > 0) focusCell(currentRow, currentCol - 1);
    return;
  }
  if (e.key === 'ArrowLeft') {
    e.preventDefault();
    if (currentCol < COLS - 1) focusCell(currentRow, currentCol + 1);
    return;
  }
  if (e.key === 'ArrowUp') {
    e.preventDefault();
    if (currentRow > 0) focusCell(currentRow - 1, currentCol);
    return;
  }
  if (e.key === 'ArrowDown') {
    e.preventDefault();
    if (currentRow < ROWS - 1) focusCell(currentRow + 1, currentCol);
    return;
  }

  // Tab → advance (Shift+Tab → retreat)
  if (e.key === 'Tab') {
    e.preventDefault();
    if (e.shiftKey) {
      retreatCursor();
    } else {
      advanceCursor();
    }
    return;
  }
}

// ===== Helpers =====
function isHebrewLetter(key) {
  if (key.length !== 1) return false;
  const code = key.charCodeAt(0);
  return code >= 0x05D0 && code <= 0x05EA;
}

function toggleMode() {
  mode = mode === 'row' ? 'col' : 'row';
  updateModeIndicator();
  updateHighlight();
}

// ===== Cursor Movement =====
function advanceCursor() {
  if (mode === 'row') {
    if (currentCol < COLS - 1) focusCell(currentRow, currentCol + 1);
  } else {
    if (currentRow < ROWS - 1) focusCell(currentRow + 1, currentCol);
  }
}

function retreatCursor() {
  if (mode === 'row') {
    if (currentCol > 0) focusCell(currentRow, currentCol - 1);
  } else {
    if (currentRow > 0) focusCell(currentRow - 1, currentCol);
  }
}

function focusCell(row, col) {
  currentRow = row;
  currentCol = col;
  grid[row][col].focus();
  updateHighlight();
}

// ===== Highlight =====
function updateHighlight() {
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      grid[r][c].classList.remove('highlight');
    }
  }

  if (mode === 'row') {
    for (let c = 0; c < COLS; c++) {
      grid[currentRow][c].classList.add('highlight');
    }
  } else {
    for (let r = 0; r < ROWS; r++) {
      grid[r][currentCol].classList.add('highlight');
    }
  }
  updateActiveDefinition();
}

function updateModeIndicator() {
  const indicator = document.getElementById('mode-indicator');
  if (mode === 'row') {
    indicator.textContent = 'מצב: שורה ↔';
    indicator.classList.remove('col-mode');
  } else {
    indicator.textContent = 'מצב: עמודה ↕';
    indicator.classList.add('col-mode');
  }
}

// ===== Source Frame Capture =====
// The embedded page is cross-origin, so its pixels can't be read directly.
// Instead we capture the current tab (Screen Capture API) and crop the
// frame's region. The stream is kept open so later extractions don't re-prompt.
let captureStream = null;
const OCR_TARGET_SCALE = 2; // captured pixels per CSS pixel fed to OCR

async function getCaptureStream() {
  if (captureStream && captureStream.getVideoTracks().some(t => t.readyState === 'live')) {
    return captureStream;
  }
  captureStream = await navigator.mediaDevices.getDisplayMedia({
    video: { displaySurface: 'browser' },
    audio: false,
    preferCurrentTab: true,
    selfBrowserSurface: 'include',
  });
  captureStream.getVideoTracks()[0].addEventListener('ended', () => {
    captureStream = null;
  });
  return captureStream;
}

async function captureSourceFrame() {
  const frame = document.getElementById('source-frame');
  const stream = await getCaptureStream();

  const video = document.createElement('video');
  video.muted = true;
  video.srcObject = stream;
  await video.play();
  // Wait for a fresh frame so the capture reflects the current view
  await new Promise(resolve =>
    video.requestVideoFrameCallback ? video.requestVideoFrameCallback(resolve) : setTimeout(resolve, 100)
  );

  // Captured frame covers the tab viewport; map CSS pixels to video pixels
  const scaleX = video.videoWidth / window.innerWidth;
  const scaleY = video.videoHeight / window.innerHeight;
  const rect = frame.getBoundingClientRect();
  const x = (rect.left + frame.clientLeft) * scaleX;
  const y = (rect.top + frame.clientTop) * scaleY;
  const w = frame.clientWidth * scaleX;
  const h = frame.clientHeight * scaleY;

  // Upscale so the image has ~2 pixels per CSS pixel: Tesseract misreads
  // small text, e.g. when the newspaper is zoomed out to fit a narrow column.
  const upscale = Math.min(3, Math.max(1, OCR_TARGET_SCALE / scaleX));

  const canvas = document.createElement('canvas');
  canvas.width = Math.round(w * upscale);
  canvas.height = Math.round(h * upscale);
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(video, x, y, w, h, 0, 0, canvas.width, canvas.height);

  video.pause();
  video.srcObject = null;
  return canvas;
}

// ===== OCR with Tesseract.js =====
function setupOCR() {
  const extractBtn = document.getElementById('extract-btn');
  const extractedText = document.getElementById('extracted-text');

  extractBtn.addEventListener('click', async () => {
    // Show loading state
    extractBtn.disabled = true;
    extractBtn.classList.add('loading');

    try {
      const canvas = await captureSourceFrame();
      const result = await Tesseract.recognize(canvas, 'heb', {
        logger: (info) => {
          if (info.status === 'recognizing text') {
            const pct = Math.round(info.progress * 100);
            extractBtn.dataset.progress = pct;
          }
        }
      });

      // Show extracted text
      extractedText.textContent = result.data.text;
      updateDefinitions('list');
    } catch (err) {
      console.error('OCR error:', err);
      extractedText.textContent = err.name === 'NotAllowedError'
        ? 'נדרשת הרשאה ללכידת המסך כדי לחלץ טקסט.'
        : 'שגיאה בחילוץ טקסט. נסו שנית.';
      updateDefinitions('text');
    } finally {
      // Reset button
      extractBtn.disabled = false;
      extractBtn.classList.remove('loading');
    }
  });

  // Prevent extracted text area from capturing crossword keyboard shortcuts
  extractedText.addEventListener('keydown', (e) => {
    e.stopPropagation();
  });
}

// ===== Save / Load =====
// Puzzles are saved as JSON files in a folder the user picks once (e.g. an
// Insync-synced folder). The folder handle is kept in IndexedDB so it is
// remembered across sessions. Browsers without the File System Access API
// fall back to plain download / file upload.
const FS_SUPPORTED = 'showDirectoryPicker' in window;
const LAST_NAME_KEY = 'crossword.lastFileName';
let dirHandle = null;

function setupSaveLoad() {
  const saveBtn = document.getElementById('save-btn');
  const loadBtn = document.getElementById('load-btn');
  const folderBtn = document.getElementById('folder-btn');
  const loadInput = document.getElementById('load-input');

  saveBtn.addEventListener('click', openSaveDialog);
  loadBtn.addEventListener('click', openLoadDialog);
  loadInput.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    loadInput.value = ''; // reset so the same file can be loaded again
    if (file) await loadFromFile(file);
  });

  if (FS_SUPPORTED) {
    folderBtn.addEventListener('click', async () => {
      try {
        await pickFolder();
      } catch (err) {
        if (err.name !== 'AbortError') reportError('שגיאה בבחירת תיקייה', err);
      }
    });
    restoreFolder();
  } else {
    folderBtn.hidden = true;
  }

  setupSaveDialog();
  setupLoadDialog();
}

// ----- Folder handle persistence (IndexedDB) -----
function idb(mode, fn) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open('blank-crossword', 1);
    open.onupgradeneeded = () => open.result.createObjectStore('handles');
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction('handles', mode);
      const req = fn(tx.objectStore('handles'));
      tx.oncomplete = () => { db.close(); resolve(req.result); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    };
  });
}

async function restoreFolder() {
  try {
    dirHandle = (await idb('readonly', s => s.get('dir'))) || null;
  } catch (err) {
    console.warn('Could not read saved folder:', err);
  }
  updateFolderStatus();
}

async function pickFolder() {
  const handle = await window.showDirectoryPicker({
    id: 'crosswords',
    mode: 'readwrite',
    startIn: dirHandle || 'documents',
  });
  dirHandle = handle;
  try {
    await idb('readwrite', s => s.put(handle, 'dir'));
  } catch (err) {
    console.warn('Could not remember folder:', err);
  }
  updateFolderStatus();
  return handle;
}

// Returns a folder handle with read/write permission, asking the user if needed.
// Must be called from a user gesture (permission prompts require one).
async function getFolder() {
  if (dirHandle) {
    const opts = { mode: 'readwrite' };
    if ((await dirHandle.queryPermission(opts)) === 'granted') return dirHandle;
    if ((await dirHandle.requestPermission(opts)) === 'granted') return dirHandle;
  }
  return pickFolder();
}

function updateFolderStatus() {
  setStatus(dirHandle ? `📁 ${dirHandle.name}` : 'לא נבחרה תיקייה');
}

function setStatus(text, isError = false) {
  const el = document.getElementById('file-status');
  el.textContent = text;
  el.title = text; // full text on hover when truncated
  el.classList.toggle('error', isError);
}

function reportError(message, err) {
  console.error(message, err);
  setStatus(`⚠️ ${message}`, true);
}

// ----- File names -----
function getLastName() {
  try { return localStorage.getItem(LAST_NAME_KEY); } catch { return null; }
}

function setLastName(name) {
  try { localStorage.setItem(LAST_NAME_KEY, name); } catch { /* ignore */ }
}

function todayName() {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}.json`;
}

function normalizeName(raw) {
  let name = raw.trim().replace(/[\\/:*?"<>|]/g, '-');
  if (!name) return '';
  if (!name.toLowerCase().endsWith('.json')) name += '.json';
  return name;
}

// ----- Save dialog -----
function setupSaveDialog() {
  const dialog = document.getElementById('save-dialog');
  const form = document.getElementById('save-form');
  const input = document.getElementById('save-name');
  const warning = document.getElementById('save-warning');
  const confirmBtn = document.getElementById('save-confirm');

  document.getElementById('save-cancel').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', refocusGrid);

  // Editing the name cancels a pending overwrite confirmation
  input.addEventListener('input', () => {
    warning.hidden = true;
    confirmBtn.textContent = 'שמור';
    delete form.dataset.confirmed;
  });

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = normalizeName(input.value);
    if (!name) return;

    try {
      if (FS_SUPPORTED) {
        const folder = await getFolder();
        if (form.dataset.confirmed !== name && await fileExists(folder, name)) {
          warning.textContent = `הקובץ "${name}" כבר קיים. ללחוץ שוב כדי להחליף אותו.`;
          warning.hidden = false;
          confirmBtn.textContent = 'החלף';
          form.dataset.confirmed = name;
          return;
        }
        await writeFile(folder, name, serializeState());
        setStatus(`✅ נשמר: ${folder.name}/${name}`);
      } else {
        downloadFile(name, serializeState());
        setStatus(`✅ הורד: ${name}`);
      }
      setLastName(name);
      dialog.close();
    } catch (err) {
      if (err.name === 'AbortError') return; // user cancelled the folder picker
      dialog.close();
      reportError('שגיאה בשמירת הקובץ', err);
    }
  });
}

function openSaveDialog() {
  const dialog = document.getElementById('save-dialog');
  const input = document.getElementById('save-name');
  const form = document.getElementById('save-form');

  document.getElementById('save-folder').textContent = FS_SUPPORTED
    ? (dirHandle ? `תיקייה: ${dirHandle.name}` : 'תתבקשו לבחור תיקייה')
    : 'הקובץ יורד לתיקיית ההורדות';
  document.getElementById('save-warning').hidden = true;
  document.getElementById('save-confirm').textContent = 'שמור';
  delete form.dataset.confirmed;

  input.value = getLastName() || todayName();
  dialog.showModal();
  // Select the name without the extension for quick editing
  input.setSelectionRange(0, input.value.replace(/\.json$/i, '').length);
}

async function fileExists(folder, name) {
  try {
    await folder.getFileHandle(name);
    return true;
  } catch (err) {
    if (err.name === 'NotFoundError') return false;
    throw err;
  }
}

async function writeFile(folder, name, text) {
  const handle = await folder.getFileHandle(name, { create: true });
  const writable = await handle.createWritable();
  await writable.write(text);
  await writable.close();
}

function downloadFile(name, text) {
  const blob = new Blob([text], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

// ----- Load dialog -----
function setupLoadDialog() {
  const dialog = document.getElementById('load-dialog');
  document.getElementById('load-cancel').addEventListener('click', () => dialog.close());
  document.getElementById('load-other').addEventListener('click', () => {
    dialog.close();
    document.getElementById('load-input').click();
  });
  dialog.addEventListener('close', refocusGrid);
}

async function openLoadDialog() {
  if (!FS_SUPPORTED) {
    document.getElementById('load-input').click();
    return;
  }

  const dialog = document.getElementById('load-dialog');
  const list = document.getElementById('load-list');

  let folder;
  try {
    folder = await getFolder();
  } catch (err) {
    if (err.name !== 'AbortError') reportError('אין גישה לתיקייה', err);
    return;
  }

  document.getElementById('load-folder').textContent = `תיקייה: ${folder.name}`;
  list.replaceChildren();

  try {
    const files = [];
    for await (const entry of folder.values()) {
      if (entry.kind === 'file' && entry.name.toLowerCase().endsWith('.json')) {
        files.push(await entry.getFile());
      }
    }
    files.sort((a, b) => b.lastModified - a.lastModified);

    if (files.length === 0) {
      const li = document.createElement('li');
      li.className = 'load-empty';
      li.textContent = 'אין תשבצים שמורים בתיקייה';
      list.appendChild(li);
    }

    for (const file of files) {
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'load-item';
      const name = document.createElement('span');
      name.textContent = file.name;
      const date = document.createElement('span');
      date.className = 'load-date';
      date.textContent = new Date(file.lastModified).toLocaleString('he-IL', {
        dateStyle: 'short', timeStyle: 'short',
      });
      btn.append(name, date);
      btn.addEventListener('click', async () => {
        dialog.close();
        if (await loadFromFile(file)) setLastName(file.name);
      });
      li.appendChild(btn);
      list.appendChild(li);
    }
  } catch (err) {
    reportError('שגיאה בקריאת התיקייה', err);
    return;
  }

  dialog.showModal();
  list.querySelector('button')?.focus();
}

// ----- Serialization -----
// File format v2:
// {
//   version: 2,
//   horizontal: [{ label: "א", words: [{ clue, answer, cells: "2-6" }] }],
//   vertical:   [{ label: "1", words: [{ clue, answer, cells: "ב-ה" }] }],
//   grid: [".שמוני.אסהי.", ...],   // one string per row, column 1 first
//   definitions: "<raw OCR text>"
// }
// Answers are in Hebrew reading order: a row's word starts at its rightmost
// cell, a column's at its top cell. In answers and grid rows, "_" is an empty
// cell; in grid rows "." is an end-of-word (black) cell. The grid is the
// source of truth on load (answers alone can't place every cell); the word
// lists are derived from it for reading. v1 files ({ definitions, grid:
// [[cell, ...], ...] }) still load.
const EMPTY_CHAR = '_';
const BLACK_CHAR = '.';

function cellChar(cell) {
  if (cell.classList.contains('black')) return BLACK_CHAR;
  return cell.textContent || EMPTY_CHAR;
}

function lineCells(kind, index) {
  return kind === 'row' ? grid[index] : grid.map(row => row[index]);
}

// Words = runs of 2+ non-black cells, in reading order: [{ start, end }]
// (`end` exclusive)
function wordRuns(cells) {
  const runs = [];
  let start = 0;
  for (let i = 0; i <= cells.length; i++) {
    if (i === cells.length || cells[i].classList.contains('black')) {
      if (i - start > 1) runs.push({ start, end: i });
      start = i + 1;
    }
  }
  return runs;
}

// Pair each word of a row/column with its clue (k-th word ↔ k-th clue).
// Unmatched clues get an empty answer; unmatched words an empty clue.
function buildWordEntries(kind, entries) {
  const count = kind === 'row' ? ROWS : COLS;
  const posLabel = (i) => (kind === 'row' ? String(i + 1) : HEBREW_LABELS[i]);
  const lineLabel = (i) => (kind === 'row' ? HEBREW_LABELS[i] : String(i + 1));

  const result = [];
  for (let i = 0; i < count; i++) {
    const cells = lineCells(kind, i);
    const runs = wordRuns(cells);
    const clues = entries?.[i]?.clues || [];
    const words = [];
    for (let k = 0; k < Math.max(runs.length, clues.length); k++) {
      const run = runs[k];
      words.push({
        clue: clues[k] || '',
        answer: run ? cells.slice(run.start, run.end).map(cellChar).join('') : '',
        cells: run ? `${posLabel(run.start)}-${posLabel(run.end - 1)}` : '',
      });
    }
    result.push({ label: lineLabel(i), words });
  }
  return result;
}

function serializeState() {
  const text = document.getElementById('extracted-text').textContent || '';
  const parsed = text.trim() ? parseDefinitions(text) : null;

  return JSON.stringify({
    version: 2,
    horizontal: buildWordEntries('row', parsed?.rows),
    vertical: buildWordEntries('col', parsed?.cols),
    grid: grid.map(row => row.map(cellChar).join('')),
    definitions: text,
  }, null, 2);
}

async function loadFromFile(file) {
  try {
    const data = JSON.parse(await file.text());
    restoreState(data);
    setStatus(`📂 נטען: ${file.name}`);
    return true;
  } catch (err) {
    reportError(`שגיאה בטעינת ${file.name}`, err);
    return false;
  }
}

function refocusGrid() {
  grid[currentRow][currentCol].focus();
}

function restoreState(data) {
  // Restore grid
  if (data.grid) {
    for (let r = 0; r < ROWS; r++) {
      for (let c = 0; c < COLS; c++) {
        const cell = grid[r][c];
        // v2 rows are strings ("_" = empty), v1 rows are arrays ("" = empty)
        const row = data.grid[r];
        let value = (typeof row === 'string' ? [...row][c] : row?.[c]) || '';
        if (value === EMPTY_CHAR) value = '';
        cell.classList.remove('black');
        if (value === BLACK_CHAR) {
          cell.textContent = '';
          cell.classList.add('black');
        } else {
          cell.textContent = normalizeHebrew(value);
        }
      }
    }
  }

  // Restore definitions text
  const extractedText = document.getElementById('extracted-text');
  extractedText.textContent = data.definitions || '';
  updateDefinitions('list');

  // Reset cursor to top-right
  focusCell(0, 0);
}

// ===== Definitions List =====
// The OCR text is parsed (definitions.js) into per-row and per-column entries
// and shown as a list. The entry for the cursor's row (or column, in column
// mode) is highlighted, and within it the clue of the word under the cursor.
let parsedDefs = null;
let defsView = 'list';

function setupDefinitions() {
  const extractedText = document.getElementById('extracted-text');

  document.querySelectorAll('.defs-tab').forEach(tab => {
    tab.addEventListener('click', () => updateDefinitions(tab.dataset.view));
  });

  // Re-parse as the user corrects the OCR text
  let timer = null;
  extractedText.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => updateDefinitions(), 300);
  });

  const list = document.getElementById('definitions-list');
  list.addEventListener('click', (e) => {
    if (e.target.closest('.def-clue.editing')) return;
    const entry = e.target.closest('.def-entry');
    if (!entry) return;
    const index = Number(entry.dataset.index);
    const clueEl = e.target.closest('.def-clue');
    if (clueEl) {
      const word = [...entry.querySelectorAll('.def-clue')].indexOf(clueEl);
      selectClue(entry.dataset.kind, index, word);
      return;
    }
    selectedClue = null;
    if (entry.dataset.kind === 'row') {
      mode = 'row';
      updateModeIndicator();
      focusCell(index, 0);
    } else {
      mode = 'col';
      updateModeIndicator();
      focusCell(0, index);
    }
  });

  // Fixing OCR errors: double-click a clue to edit it in place; double-click
  // a line's label, or a line that wasn't recognized, to open the text view
  // there (an unrecognized line's label is misread somewhere in the
  // selected stretch, e.g. "ר." for "ד.")
  list.addEventListener('dblclick', (e) => {
    const entryEl = e.target.closest('.def-entry');
    if (!entryEl || !parsedDefs || e.target.closest('.def-clue.editing')) return;
    const kind = entryEl.dataset.kind;
    const entry = (kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[Number(entryEl.dataset.index)];
    if (entry.missing) {
      showTextRange(entry.zone);
      return;
    }
    const clueEl = e.target.closest('.def-clue');
    if (clueEl) {
      const k = [...entryEl.querySelectorAll('.def-clue')].indexOf(clueEl);
      editClue(clueEl, entry.clueSpans[k], e);
    } else if (e.target.closest('.def-label')) {
      showTextRange(entry.span);
    }
  });
}

// A DOM Range over characters [start, end) of an element's textContent
function textRange(root, start, end) {
  const range = document.createRange();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let pos = 0;
  let node;
  let startSet = false;
  let last = null;
  while ((node = walker.nextNode())) {
    const len = node.length;
    if (!startSet && start <= pos + len) {
      range.setStart(node, start - pos);
      startSet = true;
    }
    if (startSet && end <= pos + len) {
      range.setEnd(node, end - pos);
      return range;
    }
    pos += len;
    last = node;
  }
  if (!startSet) range.setStart(root, root.childNodes.length);
  if (last) range.setEnd(last, last.length);
  return range;
}

// Open the text view with characters [start, end) selected
function showTextRange({ start, end }) {
  updateDefinitions('text');
  const box = document.getElementById('extracted-text');
  box.focus();
  const range = textRange(box, start, end);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
  const r = range.getBoundingClientRect();
  const b = box.getBoundingClientRect();
  if (r.top < b.top || r.bottom > b.bottom) box.scrollTop += r.top - b.top - b.height / 3;
}

// Edit one clue in the list: Enter (or clicking elsewhere) saves the fix into
// the OCR text, Esc cancels. Typing "/" splits it into two clues.
function editClue(el, span, e) {
  const original = el.textContent;
  el.contentEditable = 'true';
  el.spellcheck = false;
  el.classList.add('editing');
  el.focus();
  // Caret where the user double-clicked
  const sel = window.getSelection();
  sel.removeAllRanges();
  const at = document.caretRangeFromPoint?.(e.clientX, e.clientY);
  if (at && el.contains(at.startContainer)) {
    sel.addRange(at);
  } else {
    const all = document.createRange();
    all.selectNodeContents(el);
    sel.addRange(all);
  }

  let done = false;
  const finish = (save, viaKey = false) => {
    if (done) return;
    done = true;
    el.contentEditable = 'false';
    el.classList.remove('editing');
    const text = el.textContent.replace(/\s+/g, ' ').trim();
    if (save && text && text !== original) {
      const box = document.getElementById('extracted-text');
      const range = textRange(box, span.start, span.end);
      range.deleteContents();
      range.insertNode(document.createTextNode(text));
      box.normalize();
    }
    updateDefinitions(); // re-parse and redraw the list
    if (viaKey) refocusGrid(); // (a click elsewhere keeps its own focus)
  };
  el.addEventListener('keydown', (ev) => {
    ev.stopPropagation();
    if (ev.key === 'Enter') { ev.preventDefault(); finish(true, true); }
    if (ev.key === 'Escape') { ev.preventDefault(); finish(false, true); }
  });
  el.addEventListener('blur', () => finish(true), { once: true });
}

// Re-parse the text, rebuild the list, and show the requested view
// ('list' | 'text'; omitted = keep the current view).
function updateDefinitions(view) {
  const text = document.getElementById('extracted-text').textContent;
  parsedDefs = text.trim() ? parseDefinitions(text) : null;
  const found = parsedDefs
    ? [...parsedDefs.rows, ...parsedDefs.cols].filter(e => !e.missing).length
    : 0;

  if (view) defsView = view;
  if (found === 0 && defsView === 'list') defsView = 'text';

  renderDefinitionsList();
  showDefinitionsView(!!text.trim());
  updateActiveDefinition();
}

function showDefinitionsView(hasText) {
  const tabs = document.getElementById('defs-tabs');
  const list = document.getElementById('definitions-list');
  const extractedText = document.getElementById('extracted-text');

  document.getElementById('defs-footer').hidden = !hasText;
  document.getElementById('defs-empty').hidden = hasText;
  list.hidden = !hasText || defsView !== 'list';
  extractedText.classList.toggle('visible', hasText && defsView === 'text');
  tabs.querySelectorAll('.defs-tab').forEach(tab => {
    const active = tab.dataset.view === defsView;
    tab.classList.toggle('active', active);
    tab.setAttribute('aria-selected', active);
  });
}

function renderDefinitionsList() {
  const list = document.getElementById('definitions-list');
  list.replaceChildren();
  if (!parsedDefs) return;

  const section = (title, kind, entries) => {
    const wrap = document.createElement('section');
    wrap.className = 'def-section';
    const h = document.createElement('h3');
    h.textContent = title;
    wrap.appendChild(h);
    const ol = document.createElement('ol');
    entries.forEach((entry, i) => {
      const li = document.createElement('li');
      li.className = 'def-entry' + (entry.missing ? ' missing' : '');
      li.dataset.kind = kind;
      li.dataset.index = i;
      const label = document.createElement('span');
      label.className = 'def-label';
      label.textContent = entry.label;
      if (!entry.missing) label.title = 'לחיצה כפולה: הצגת השורה בטקסט';
      const clues = document.createElement('span');
      clues.className = 'def-clues';
      if (entry.missing) {
        clues.textContent = 'לא זוהה — לחיצה כפולה לתיקון בטקסט';
        li.title = 'לחיצה כפולה: פתיחת הטקסט במקום שבו התווית אמורה להופיע';
      } else {
        entry.clues.forEach((clue, k) => {
          if (k > 0) {
            const sep = document.createElement('span');
            sep.className = 'def-sep';
            sep.textContent = ' / ';
            clues.appendChild(sep);
          }
          const c = document.createElement('span');
          c.className = 'def-clue';
          c.textContent = clue;
          c.title = 'לחיצה: בחירה לרמז · לחיצה כפולה: עריכה';
          clues.appendChild(c);
        });
      }
      li.append(label, clues);
      ol.appendChild(li);
    });
    wrap.appendChild(ol);
    return wrap;
  };

  list.append(
    section('אופקי', 'row', parsedDefs.rows),
    section('אנכי', 'col', parsedDefs.cols),
  );
}

// Index of the word (run of 2+ non-black cells) containing position `pos`
// in a line of cells, or -1 if the cursor is on a black cell or a 1-cell run.
function wordIndexAt(cells, pos) {
  return wordRuns(cells).findIndex(run => pos >= run.start && pos < run.end);
}

function updateActiveDefinition() {
  syncSelectedClue();
  refreshHintBox();
  const list = document.getElementById('definitions-list');
  list.querySelectorAll('.def-entry.active').forEach(el => el.classList.remove('active'));
  list.querySelectorAll('.def-clue.active').forEach(el => el.classList.remove('active'));
  if (!parsedDefs) return;

  const kind = mode === 'row' ? 'row' : 'col';
  const index = mode === 'row' ? currentRow : currentCol;
  const entry = list.querySelector(`.def-entry[data-kind="${kind}"][data-index="${index}"]`);
  if (!entry) return;
  entry.classList.add('active');

  const line = lineCells(mode, mode === 'row' ? currentRow : currentCol);
  const word = targetWordIndex(kind, index, line, mode === 'row' ? currentCol : currentRow);
  if (word >= 0) entry.querySelectorAll('.def-clue')[word]?.classList.add('active');

  // Scroll only the list (scrollIntoView could also shift the whole page)
  if (!list.hidden) {
    const lr = list.getBoundingClientRect();
    const er = entry.getBoundingClientRect();
    if (er.top < lr.top) list.scrollTop += er.top - lr.top - 8;
    else if (er.bottom > lr.bottom) list.scrollTop += er.bottom - lr.bottom + 8;
  }
}

// ===== Layout: resizable columns & grid sizing =====
// The newspaper and definitions columns have user-set widths (dragged via
// the dividers, remembered per browser); the crossword column takes the
// rest, and its cell size is fitted to both its width and the window height.
const LAYOUT_KEY = 'crossword.columnWidths';
const MIN_SIDE_W = 200;
const MIN_CELL = 26;
const MAX_CELL = 44;
const SIDE_PANEL_IDS = ['source-panel', 'definitions-panel'];
let columnWidths = null; // { 'source-panel': px, 'definitions-panel': px }

function setupLayout() {
  try {
    columnWidths = JSON.parse(localStorage.getItem(LAYOUT_KEY)) || null;
  } catch {
    columnWidths = null;
  }
  applyColumnWidths();

  document.querySelectorAll('.splitter').forEach(setupSplitter);

  window.addEventListener('resize', applyColumnWidths);
  new ResizeObserver(fitGrid).observe(document.querySelector('.crossword-panel'));
}

function containerInnerWidth() {
  const container = document.querySelector('.container');
  const cs = getComputedStyle(container);
  const splitters = [...container.querySelectorAll('.splitter')]
    .reduce((sum, el) => sum + el.offsetWidth, 0);
  return container.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - splitters;
}

// Width the crossword column needs for a given cell size
function gridColumnWidth(cell) {
  return cell * 12 + 80; // row labels + wrapper padding
}

function defaultColumnWidths() {
  // Give the crossword only the width it can use at the height-limited cell size
  const cell = Math.max(MIN_CELL, Math.min(MAX_CELL, gridCellLimits().byHeight));
  const free = containerInnerWidth() - gridColumnWidth(cell);
  const source = Math.max(MIN_SIDE_W, Math.round(free * 0.6));
  const defs = Math.max(MIN_SIDE_W, free - source);
  return { 'source-panel': source, 'definitions-panel': defs };
}

// Apply saved (or default) widths, shrinking them if the window is too
// small to also fit the crossword at its minimum size. The saved values
// are kept, so widening the window restores them.
function applyColumnWidths() {
  const wanted = columnWidths || defaultColumnWidths();
  let source = wanted['source-panel'];
  let defs = wanted['definitions-panel'];

  const maxSides = containerInnerWidth() - gridColumnWidth(MIN_CELL);
  const excess = source + defs - maxSides;
  if (excess > 0) {
    // Shrink both proportionally; if one hits its minimum, take the rest
    // from the other.
    const ratio = source / (source + defs);
    defs = Math.max(MIN_SIDE_W, Math.round(defs - excess * (1 - ratio)));
    source = Math.max(MIN_SIDE_W, maxSides - defs);
    defs = Math.max(MIN_SIDE_W, maxSides - source);
  }

  document.getElementById('source-panel').style.width = `${source}px`;
  document.getElementById('definitions-panel').style.width = `${defs}px`;
}

function saveColumnWidths() {
  try {
    if (columnWidths) localStorage.setItem(LAYOUT_KEY, JSON.stringify(columnWidths));
    else localStorage.removeItem(LAYOUT_KEY);
  } catch { /* ignore */ }
}

function setupSplitter(splitter) {
  const panel = document.getElementById(splitter.dataset.panel);

  const setWidth = (px) => {
    const others = SIDE_PANEL_IDS
      .filter(id => id !== panel.id)
      .reduce((sum, id) => sum + document.getElementById(id).offsetWidth, 0);
    const max = containerInnerWidth() - gridColumnWidth(MIN_CELL) - others;
    const width = Math.round(Math.min(max, Math.max(MIN_SIDE_W, px)));
    columnWidths = {
      'source-panel': document.getElementById('source-panel').offsetWidth,
      'definitions-panel': document.getElementById('definitions-panel').offsetWidth,
      [panel.id]: width,
    };
    applyColumnWidths();
  };

  // The panel is on the divider's right (RTL), so dragging left widens it
  splitter.addEventListener('pointerdown', (e) => {
    e.preventDefault();
    const startX = e.clientX;
    const startW = panel.offsetWidth;
    splitter.setPointerCapture(e.pointerId);
    splitter.classList.add('dragging');
    document.body.classList.add('resizing');

    const move = (ev) => setWidth(startW + (startX - ev.clientX));
    const up = () => {
      splitter.releasePointerCapture(e.pointerId);
      splitter.classList.remove('dragging');
      document.body.classList.remove('resizing');
      splitter.removeEventListener('pointermove', move);
      splitter.removeEventListener('pointerup', up);
      splitter.removeEventListener('pointercancel', up);
      saveColumnWidths();
    };
    splitter.addEventListener('pointermove', move);
    splitter.addEventListener('pointerup', up);
    splitter.addEventListener('pointercancel', up);
  });

  // Keyboard: arrows resize (Shift = bigger steps)
  splitter.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    const step = e.shiftKey ? 50 : 10;
    setWidth(panel.offsetWidth + (e.key === 'ArrowLeft' ? step : -step));
    saveColumnWidths();
  });

  // Double-click: back to the default layout
  splitter.addEventListener('dblclick', () => {
    columnWidths = null;
    saveColumnWidths();
    applyColumnWidths();
  });
}

// Largest cell size that fits the crossword column's height / width
function gridCellLimits() {
  const panel = document.querySelector('.crossword-panel');
  const wrapper = panel.querySelector('.grid-wrapper');
  const table = document.getElementById('crossword-grid');

  const cs = getComputedStyle(panel);
  const gap = parseFloat(cs.rowGap) || 0;
  const wrapperPad = wrapper.offsetHeight - table.offsetHeight;
  const headerRowH = table.rows[0].offsetHeight;
  const rowLabelW = table.rows[0].cells[0].offsetWidth;

  const otherH = [...panel.children]
    .filter(el => el !== wrapper)
    .reduce((sum, el) => sum + el.offsetHeight, 0);
  const availH = panel.clientHeight - otherH - gap * (panel.children.length - 1)
    - wrapperPad - headerRowH - 4;
  const availW = panel.clientWidth - (wrapper.offsetWidth - table.offsetWidth) - rowLabelW - 4;
  return { byHeight: availH / 12, byWidth: availW / 12 };
}

// Fit the grid cells to the crossword column's width and height
function fitGrid() {
  const { byHeight, byWidth } = gridCellLimits();
  const cell = Math.floor(Math.max(MIN_CELL, Math.min(MAX_CELL, byHeight, byWidth)));
  document.documentElement.style.setProperty('--cell', `${cell}px`);
}

// ===== Hints =====
// 💡 asks a local helper (hint-server.py → `claude -p`) for candidate answers
// to the clue of the word under the cursor. Each click goes one level deeper:
// 1 = a nudge, 2 = the letter in the cursor's cell, 3 = the full answer.
// Candidates are filtered against the letters already in the grid; nothing is
// ever written into the grid.
const HINT_URL = 'http://127.0.0.1:8765/hint';
let hint = null; // { key, level, clue, pattern, placements, lengths, anchor, offset, nudge, candidates, loading }

function setupHints() {
  document.getElementById('hint-btn').addEventListener('click', () => {
    requestHint();
    refocusGrid();
  });
}

// ----- Hint target -----
// The clue a hint is about: one the user clicked in the list (selectedClue),
// or else the word under the cursor. The clicked clue stays selected while
// the cursor stays in its row/column.
let selectedClue = null; // { kind: 'row'|'col', index, word }

function selectClue(kind, index, word) {
  selectedClue = { kind, index, word };
  mode = kind;
  updateModeIndicator();
  // Jump to the word's first cell if its position is known, else the line start
  const cells = lineCells(kind, index);
  const runs = wordRuns(cells);
  const clues = (kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[index]?.clues || [];
  const start = runs.length === clues.length && runs[word] ? runs[word].start : 0;
  if (kind === 'row') focusCell(index, start);
  else focusCell(start, index);
}

// Drop the selection when the cursor leaves its line, or (once positions are
// known) moves onto a different word.
function syncSelectedClue() {
  if (!selectedClue) return;
  const kind = mode === 'row' ? 'row' : 'col';
  const index = kind === 'row' ? currentRow : currentCol;
  if (selectedClue.kind !== kind || selectedClue.index !== index) {
    selectedClue = null;
    return;
  }
  const cells = lineCells(kind, index);
  const runs = wordRuns(cells);
  const clues = (kind === 'row' ? parsedDefs?.rows : parsedDefs?.cols)?.[index]?.clues || [];
  if (runs.length === clues.length) {
    const cursorWord = wordIndexAt(cells, kind === 'row' ? currentCol : currentRow);
    if (cursorWord >= 0 && cursorWord !== selectedClue.word) selectedClue = null;
  }
}

function targetWordIndex(kind, index, cells, pos) {
  if (selectedClue && selectedClue.kind === kind && selectedClue.index === index) {
    return selectedClue.word;
  }
  return wordIndexAt(cells, pos);
}

// The hint target: its clue, and - only when its cells are certain - the
// letter pattern ("_" = empty) and the cursor's offset in it.
function currentWordContext() {
  if (!parsedDefs) return { error: 'אין הגדרות — חלצו טקסט או טענו תשבץ.' };
  const kind = mode === 'row' ? 'row' : 'col';
  const lineIndex = kind === 'row' ? currentRow : currentCol;
  const pos = kind === 'row' ? currentCol : currentRow;
  const cells = lineCells(kind, lineIndex);
  const runs = wordRuns(cells);
  const entry = (kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[lineIndex];

  const wordIndex = targetWordIndex(kind, lineIndex, cells, pos);
  if (wordIndex < 0) {
    return { error: 'בחרו הגדרה ברשימה (לחיצה על ההגדרה), או הציבו את הסמן על מילה.' };
  }
  const clue = entry?.clues?.[wordIndex];
  if (!clue) return { error: 'לא נמצאה הגדרה למילה זו.' };

  // Which run of non-black cells holds the word? Certain once every word end
  // in the line is marked (as many runs as clues). Before that, only the
  // first clue (in the first run, which may hold more words after it) and
  // the last clue (in the last run) are known. Even in its run, a word may
  // not fill every cell: see wordPlacements.
  let pattern = '';
  let placements = [];
  let anchor = 'both';
  let offset = null;
  const last = entry.clues.length - 1;
  let run = null;
  let inner = {};
  if (runs.length === entry.clues.length) run = runs[wordIndex];
  else if (runs.length && runs.length < entry.clues.length) {
    // Words not yet separated. They share this run for sure only when the
    // line has a single run; otherwise they may be in any run.
    const extra = runs.length === 1 ? entry.clues.length - 1 : 0;
    if (wordIndex === 0) { run = runs[0]; inner = { end: true, extra }; }
    else if (wordIndex === last) { run = runs[runs.length - 1]; inner = { start: true, extra }; }
  }
  if (run) {
    const all = wordPlacements(kind, lineIndex, cells, run, inner);
    if (all.length) {
      // Trim the cells no placement uses (they must be black / lone letters)
      const from = Math.min(...all.map(p => p.start));
      const to = Math.max(...all.map(p => p.start + p.len));
      pattern = cells.slice(run.start + from, run.start + to).map(c => c.textContent || '_').join('');
      placements = all.map(p => ({ start: p.start - from, len: p.len }));
      const startFixed = placements.every(p => p.start === 0);
      const endFixed = placements.every(p => p.start + p.len === pattern.length);
      anchor = startFixed ? (endFixed ? 'both' : 'start') : (endFixed ? 'end' : 'none');
      if (pos >= run.start && pos < run.end) offset = pos - run.start - from;
    }
  }
  const lengths = [...new Set(placements.map(p => p.len))].sort((a, b) => a - b);
  return {
    key: `${kind}:${lineIndex}:${wordIndex}:${clue}`,
    label: entry.label, clue, pattern, placements, lengths, anchor, offset,
  };
}

// Where can the word lie within its run of non-black cells? A run that ends
// at a marked black cell has that end fixed; at the edge of the grid the
// word may stop short, leaving cells that must follow the puzzle's rules:
// - no two black cells are adjacent (in either direction), so the leftover
//   cells alternate black / letter, starting with black next to the word;
// - a leftover black cell holds no letter, has no black crossing neighbor,
//   and doesn't box in a crossing neighbor (a letter needs a word);
// - a leftover letter stands alone in this line, so it must belong to a
//   crossing word: not black (or the border) on both crossing sides.
// inner.start / inner.end: the run may hold other words before / after this
// one, so the word may also stop at a cell that can be black (empty, no
// black crossing neighbor). If inner.extra other words surely share the run,
// it must stop early enough to leave room for them: a black cell plus at
// least 2 letters each.
// Returns [{ start, len }] relative to run.start; a word has >= 2 letters.
function wordPlacements(kind, lineIndex, cells, run, inner = {}) {
  const at = (r, c) => grid[r]?.[c] || null;
  const pos = (p) => (kind === 'row' ? [lineIndex, p] : [p, lineIndex]);
  const crossingPos = (p) => {
    const [r, c] = pos(p);
    return kind === 'row' ? [[r - 1, c], [r + 1, c]] : [[r, c - 1], [r, c + 1]];
  };
  const crossing = (p) => crossingPos(p).map(([r, c]) => at(r, c));
  const isBlack = (cell) => !!cell && cell.classList.contains('black');
  const blackOrBorder = (r, c) => !at(r, c) || isBlack(at(r, c));
  // Would the letter at (r, c) be boxed in (black / border on all four
  // sides) if (br, bc) became black? Then it would belong to no word.
  const boxedBy = (r, c, br, bc) => [[r - 1, c], [r + 1, c], [r, c - 1], [r, c + 1]]
    .every(([y, x]) => (y === br && x === bc) || blackOrBorder(y, x));
  const leftoverOk = (p, black) => {
    const [a, b] = crossing(p);
    if (black) {
      const [r, c] = pos(p);
      return cells[p].textContent === '' && !isBlack(a) && !isBlack(b)
        && !crossingPos(p).some(([y, x]) => at(y, x) && boxedBy(y, x, r, c));
    }
    return (a && !isBlack(a)) || (b && !isBlack(b));
  };
  // Cells [from, to) left over beside a word; nextToWord = the cell touching it
  const sideOk = (from, to, nextToWord) => {
    for (let p = from; p < to; p++) {
      if (!leftoverOk(p, Math.abs(p - nextToWord) % 2 === 0)) return false;
    }
    return true;
  };
  const startFixed = run.start > 0;
  const endFixed = run.end < cells.length;
  const room = 3 * (inner.extra || 0);
  const startOk = (s) => {
    if (inner.start) return s === run.start ? room === 0 : s - run.start >= room && leftoverOk(s - 1, true);
    if (s === run.start) return true;
    return !startFixed && sideOk(run.start, s, s - 1);
  };
  const endOk = (e) => {
    if (inner.end) return e === run.end ? room === 0 : run.end - e >= room && leftoverOk(e, true);
    if (e === run.end) return true;
    return !endFixed && sideOk(e, run.end, e);
  };
  const out = [];
  for (let s = run.start; s <= run.end - 2; s++) {
    if (!startOk(s)) continue;
    for (let e = s + 2; e <= run.end; e++) {
      if (endOk(e)) out.push({ start: s - run.start, len: e - s });
    }
  }
  return out;
}

function normalizeHebrew(word) {
  return [...word.replace(/[םןץףך]/g, ch => ({ ם: 'מ', ן: 'נ', ץ: 'צ', ף: 'פ', ך: 'כ' })[ch])]
    .filter(ch => ch >= 'א' && ch <= 'ת').join('');
}

// Where can a candidate lie? w = { pattern ("_" = empty), placements }.
// Returns the start offsets (in the pattern) of the placements it fits.
function answerStarts(answer, w) {
  const starts = [];
  for (const { start, len } of w.placements) {
    if (len !== answer.length) continue;
    let ok = true;
    for (let i = 0; i < len && ok; i++) {
      const ch = w.pattern[start + i];
      ok = ch === '_' || answer[i] === normalizeHebrew(ch);
    }
    if (ok) starts.push(start);
  }
  return starts;
}

function placeAnswer(answer, w) {
  return answerStarts(answer, w)[0] ?? -1;
}

// [2, 3, 4, 6] -> "2–4 / 6"
function sayLengths(lengths) {
  const groups = [];
  for (const n of lengths) {
    const g = groups[groups.length - 1];
    if (g && n === g[1] + 1) g[1] = n;
    else groups.push([n, n]);
  }
  return groups.map(([a, z]) => (a === z ? `${a}` : `${a}–${z}`)).join(' / ');
}

function fitsPattern(answer, w) {
  return placeAnswer(answer, w) >= 0;
}

async function requestHint() {
  const ctx = currentWordContext();
  if (ctx.error) {
    showHint({ text: ctx.error });
    return;
  }

  // Same word as before → next level; otherwise start over
  const sameWord = hint && hint.key === ctx.key;
  const level = sameWord ? Math.min(3, hint.level + 1) : 1;
  const needFetch = !sameWord || !hint.candidates
    || (ctx.pattern
        && (hint.pattern !== ctx.pattern || JSON.stringify(hint.placements) !== JSON.stringify(ctx.placements))
        && !hint.candidates.some(c => fitsPattern(c.answer, ctx)));

  hint = { ...(sameWord ? hint : {}), ...ctx, level };
  if (needFetch) {
    hint.loading = true;
    renderHint();
    try {
      const res = await fetch(HINT_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          clue: ctx.clue, pattern: ctx.pattern, anchor: ctx.anchor, lengths: ctx.lengths,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || res.statusText);
      if (hint.key !== ctx.key) return; // cursor moved meanwhile
      hint.nudge = data.nudge;
      hint.candidates = data.candidates;
      hint.fetchedPattern = ctx.pattern;
    } catch (err) {
      if (hint.key !== ctx.key) return;
      hint.loading = false;
      // Network error: helper not running, or the page was opened as a file
      // (file:// pages have a "null" origin, which the helper refuses)
      const offline = err instanceof TypeError;
      const asFile = location.protocol === 'file:';
      showHint({
        title: `💡 ${ctx.label} · ${ctx.clue}`,
        text: asFile
          ? 'הדף נפתח כקובץ, ולכן אינו יכול לבקש רמזים.\nהפעילו python3 hint-server.py ופתחו את:\nhttp://127.0.0.1:8765'
          : offline
            ? 'עוזר הרמזים לא פועל. הפעילו במחשב זה (מתיקיית הפרויקט):\npython3 hint-server.py'
            : `שגיאה בקבלת רמז: ${err.message}`,
        error: true,
      });
      hint = null;
      return;
    }
    hint.loading = false;
  }
  renderHint();
}

function renderHint() {
  if (!hint) return;
  const title = `💡 ${hint.label} · ${hint.clue}`;
  if (hint.loading) {
    showHint({ title, text: '⏳ חושב… (כ-10 שניות)' });
    return;
  }
  // Filter by the grid's letters only when the word's cells are certain
  const fitting = hint.pattern
    ? hint.candidates.filter(c => fitsPattern(c.answer, hint))
    : hint.candidates;
  const best = fitting[0];
  const lengthNote = !hint.pattern
    ? '\n(מיקום המילה עוד לא ידוע — הרמז לפי ההגדרה בלבד. כשכל סופי המילים בשורה מסומנים, גם האותיות בתשבץ נלקחות בחשבון.)'
    : hint.anchor !== 'both'
      ? `\n(אורך אפשרי: ${sayLengths(hint.lengths)} אותיות — לא כל התאים השחורים סביב המילה מסומנים.)`
      : '';
  let text;
  if (hint.level === 1) {
    text = hint.nudge || 'אין רמז מילולי.';
    if (!best) text += '\n⚠️ אין תשובה שמתאימה לאותיות שכבר בתשבץ.';
  } else if (!best) {
    text = '⚠️ אין תשובה בטוחה שמתאימה לאותיות שכבר בתשבץ.';
  } else if (hint.level === 2) {
    // The cursor's letter, if the answer's position puts one there for sure;
    // otherwise (cursor outside the word, or the word could lie in several
    // places) the first letter and the length
    const letters = hint.offset === null || hint.offset === undefined ? []
      : [...new Set(answerStarts(best.answer, hint).map(st => best.answer[hint.offset - st]))];
    text = letters.length === 1 && letters[0]
      ? `האות בתא הסמן: ${letters[0]}`
      : `האות הראשונה: ${best.answer[0]} · אורך: ${best.answer.length} אותיות`;
    if (best.confidence !== 'high') text += ' (ביטחון נמוך)';
  } else {
    const conf = { high: 'ביטחון גבוה', medium: 'ביטחון בינוני', low: 'ביטחון נמוך' }[best.confidence] || '';
    text = `התשובה: ${best.answer} (${conf})`;
    const others = fitting.slice(1, 4).map(c => c.answer);
    if (others.length) text += `\nאפשרויות נוספות: ${others.join(', ')}`;
  }
  const levels = hint.level < 3 ? `\nלחיצה נוספת על 💡 = רמז חזק יותר (${hint.level}/3)` : '';
  showHint({ title, text: text + lengthNote + levels });
}

function showHint({ title = '', text, error = false }) {
  const box = document.getElementById('hint-box');
  box.replaceChildren();
  if (title) {
    const t = document.createElement('div');
    t.className = 'hint-title';
    t.textContent = title;
    box.appendChild(t);
  }
  const body = document.createElement('div');
  body.className = 'hint-text';
  body.textContent = text;
  box.appendChild(body);
  box.classList.toggle('error', error);
  box.hidden = false;
}

// Hide the hint when the cursor leaves its word; refresh it when letters change
function refreshHintBox() {
  const box = document.getElementById('hint-box');
  if (!box || box.hidden) return;
  if (!hint) {
    box.hidden = true;
    return;
  }
  const ctx = currentWordContext();
  if (ctx.error || ctx.key !== hint.key) {
    box.hidden = true;
    hint = null;
    return;
  }
  const shape = (w) => `${w.pattern}|${JSON.stringify(w.placements)}|${w.offset}`;
  if (!hint.loading && shape(ctx) !== shape(hint)) {
    Object.assign(hint, {
      pattern: ctx.pattern, placements: ctx.placements, lengths: ctx.lengths,
      anchor: ctx.anchor, offset: ctx.offset,
    });
    renderHint();
  }
}
