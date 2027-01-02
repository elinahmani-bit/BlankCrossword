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
  setupShortcuts();
  setupAnswers();
  setupGenerate();
  setupSolving();
  focusCell(0, 0);
  setupLocalSave();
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
        goToCell(r, c);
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
let layoutWarning = false; // the status line shows the English-letter warning

function handleKeyDown(e) {
  const cell = grid[currentRow][currentCol];

  // Ctrl/Cmd shortcuts: undo / redo (by physical key, so they also work on
  // a Hebrew layout); others are left to the browser
  if (e.ctrlKey || e.metaKey) {
    if (e.code === 'KeyZ' && !e.shiftKey) { e.preventDefault(); undo(); }
    else if (e.code === 'KeyY' || (e.code === 'KeyZ' && e.shiftKey)) { e.preventDefault(); redo(); }
    return;
  }

  // Hebrew letter input (א-ת; final forms are stored as regular letters,
  // as crosswords write them: ם→מ, ן→נ, ץ→צ, ף→פ, ך→כ)
  if (isHebrewLetter(e.key)) {
    e.preventDefault();
    if (layoutWarning) { setStatus(''); layoutWarning = false; }
    withUndo(() => {
      cell.textContent = normalizeHebrew(e.key);
      cell.classList.remove('black');
    });
    advanceCursor();
    return;
  }

  // An English letter is ignored, with a warning: Caps Lock on a Hebrew
  // layout types English capitals, and so does an English layout
  if (/^[a-z]$/i.test(e.key)) {
    e.preventDefault();
    layoutWarning = true;
    setStatus(e.getModifierState('CapsLock')
      ? '⚠️ Caps Lock דלוק - כבו אותו כדי להקליד בעברית'
      : '⚠️ המקלדת באנגלית - החליפו לעברית', true);
    return;
  }

  // Dot → black cell
  if (e.key === '.') {
    e.preventDefault();
    withUndo(() => {
      cell.textContent = '';
      cell.classList.add('black');
    });
    advanceCursor({ switchMode: true }); // after a black cell, the next one may only run one way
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
    withUndo(() => {
      if (cell.textContent || cell.classList.contains('black')) {
        cell.textContent = '';
        cell.classList.remove('black');
      } else {
        retreatCursor();
        const prevCell = grid[currentRow][currentCol];
        prevCell.textContent = '';
        prevCell.classList.remove('black');
      }
    });
    updateActiveDefinition();
    return;
  }

  // Delete → clear current cell
  if (e.key === 'Delete') {
    e.preventDefault();
    withUndo(() => {
      cell.textContent = '';
      cell.classList.remove('black');
    });
    updateActiveDefinition();
    return;
  }

  // Arrow keys navigation
  if (e.key === 'ArrowRight') {
    e.preventDefault();
    if (currentCol > 0) goToCell(currentRow, currentCol - 1);
    return;
  }
  if (e.key === 'ArrowLeft') {
    e.preventDefault();
    if (currentCol < COLS - 1) goToCell(currentRow, currentCol + 1);
    return;
  }
  if (e.key === 'ArrowUp') {
    e.preventDefault();
    if (currentRow > 0) goToCell(currentRow - 1, currentCol);
    return;
  }
  if (e.key === 'ArrowDown') {
    e.preventDefault();
    if (currentRow < ROWS - 1) goToCell(currentRow + 1, currentCol);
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
  if (forcedMode(currentRow, currentCol) === mode) {
    // Locked: this cell can only be in a word in the current direction
    const indicator = document.getElementById('mode-indicator');
    indicator.classList.remove('locked-flash');
    void indicator.offsetWidth; // restart the animation
    indicator.classList.add('locked-flash');
    return;
  }
  mode = mode === 'row' ? 'col' : 'row';
  updateModeIndicator();
  updateHighlight();
}

// A cell that can be in a word in one direction only - black cells or the
// border on both of its sides in the other direction: that direction's mode
// ('row' / 'col'), or null if both (or neither) are possible.
function forcedMode(r, c) {
  const blocked = (y, x) => !grid[y]?.[x] || grid[y][x].classList.contains('black');
  if (blocked(r, c)) return null;
  const noRow = blocked(r, c - 1) && blocked(r, c + 1);
  const noCol = blocked(r - 1, c) && blocked(r + 1, c);
  if (noRow && !noCol) return 'col';
  if (noCol && !noRow) return 'row';
  return null;
}

// ===== Cursor Movement =====
// The next cell in the current mode. After a letter the mode stays (typing
// along a word); with switchMode (after a black cell) a cell that can only run
// one way switches the mode to it, as a click or an arrow key does (goToCell).
function advanceCursor({ switchMode = false } = {}) {
  const move = switchMode ? goToCell : focusCell;
  if (mode === 'row') {
    if (currentCol < COLS - 1) move(currentRow, currentCol + 1);
  } else {
    if (currentRow < ROWS - 1) move(currentRow + 1, currentCol);
  }
}

function retreatCursor() {
  if (mode === 'row') {
    if (currentCol > 0) focusCell(currentRow, currentCol - 1);
  } else {
    if (currentRow > 0) focusCell(currentRow - 1, currentCol);
  }
}

// Move the cursor by the user's choice (click / arrow key): a cell whose word
// can only run one way switches the mode to it (see forcedMode)
function goToCell(row, col) {
  const forced = forcedMode(row, col);
  if (forced) mode = forced;
  focusCell(row, col);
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
  const locked = grid.length > 0 && forcedMode(currentRow, currentCol) === mode;
  const lock = locked ? ' 🔒' : '';
  if (mode === 'row') {
    indicator.textContent = 'מצב: שורה ↔' + lock;
    indicator.classList.remove('col-mode');
  } else {
    indicator.textContent = 'מצב: עמודה ↕' + lock;
    indicator.classList.add('col-mode');
  }
  indicator.title = locked
    ? (mode === 'row' ? 'התא יכול להיות רק במילה אופקית' : 'התא יכול להיות רק במילה אנכית')
    : '';
}

// ===== Source Frame Capture =====
// The embedded page is cross-origin, so its pixels can't be read directly.
// Instead we capture the current tab (Screen Capture API) and crop the
// frame's region. The stream is kept open so later extractions don't re-prompt.
let captureStream = null;
// Captured pixels per CSS pixel fed to OCR. 3 (with grayscale + contrast, and
// the tessdata_best model below) read the most clues right in the OCR lab
// (tools/ocr-lab): 97.8% exact, against 84.8% with 2, color and best_int.
const OCR_TARGET_SCALE = 3;
const OCR_PAD = 20; // white border around the text, in pixels
// Tesseract's most accurate Hebrew model (3.7 MB, downloaded once and kept by
// the browser), instead of Tesseract.js's default (best_int)
const OCR_MODEL = {
  langPath: 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main',
  gzip: false,
  cachePath: 'tessdata_best',
};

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

  // Upscale so the image has ~3 pixels per CSS pixel: Tesseract misreads
  // small text, e.g. when the newspaper is zoomed out to fit a narrow column.
  const upscale = Math.min(4, Math.max(1, OCR_TARGET_SCALE / scaleX));

  const canvas = document.createElement('canvas');
  canvas.width = Math.round(w * upscale);
  canvas.height = Math.round(h * upscale);
  const ctx = canvas.getContext('2d');
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(video, x, y, w, h, 0, 0, canvas.width, canvas.height);

  video.pause();
  video.srcObject = null;
  return prepareForOcr(canvas);
}

// Grayscale, contrast stretched (the darkest 1% black, the lightest 1%
// white; light text on dark is inverted), with a white border
function prepareForOcr(canvas) {
  const { width: w, height: h } = canvas;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  const image = ctx.getImageData(0, 0, w, h);
  const px = image.data;
  const gray = new Float32Array(w * h);
  let sum = 0;
  for (let i = 0; i < gray.length; i++) {
    gray[i] = 0.299 * px[4 * i] + 0.587 * px[4 * i + 1] + 0.114 * px[4 * i + 2];
    sum += gray[i];
  }
  if (sum / gray.length < 128) gray.forEach((v, i) => { gray[i] = 255 - v; });
  const hist = new Uint32Array(256);
  gray.forEach((v) => { hist[Math.min(255, v | 0)]++; });
  const at = (q) => {
    let n = 0;
    for (let i = 0; i < 256; i++) {
      n += hist[i];
      if (n >= q * gray.length) return i;
    }
    return 255;
  };
  const lo = at(0.01);
  const hi = at(0.99);
  const range = hi > lo ? hi - lo : 255;
  for (let i = 0; i < gray.length; i++) {
    const v = Math.max(0, Math.min(255, ((gray[i] - (hi > lo ? lo : 0)) * 255) / range));
    px[4 * i] = px[4 * i + 1] = px[4 * i + 2] = v;
    px[4 * i + 3] = 255;
  }
  ctx.putImageData(image, 0, 0);

  const out = document.createElement('canvas');
  out.width = w + 2 * OCR_PAD;
  out.height = h + 2 * OCR_PAD;
  const octx = out.getContext('2d');
  octx.fillStyle = '#fff';
  octx.fillRect(0, 0, out.width, out.height);
  octx.drawImage(canvas, OCR_PAD, OCR_PAD);
  return out;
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
        ...OCR_MODEL,
        logger: (info) => {
          if (info.status === 'recognizing text') {
            const pct = Math.round(info.progress * 100);
            extractBtn.dataset.progress = pct;
          }
        }
      });

      // Show extracted text
      extractedText.textContent = result.data.text;
      endGeneratedPuzzle();   // definitions from the newspaper: a newspaper puzzle now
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
  const loadInput = document.getElementById('load-input');

  loadInput.addEventListener('change', async (e) => {
    const file = e.target.files[0];
    loadInput.value = ''; // reset so the same file can be loaded again
    if (file) await loadFromFile(file);
  });

  if (FS_SUPPORTED) restoreFolder();

  setupSaveDialog();
  setupLoadDialog();
}

// Ctrl+Shift+O: choose the save folder (browsers with the File System Access API only)
async function chooseFolder() {
  if (!FS_SUPPORTED) return;
  try {
    await pickFolder();
  } catch (err) {
    if (err.name !== 'AbortError') reportError('שגיאה בבחירת תיקייה', err);
  }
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
  // At startup: the folder only if one was chosen, and not over another
  // message (the local save's "continuing" note); a visitor needs no folder
  if (dirHandle && !document.getElementById('file-status').textContent) updateFolderStatus();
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
  setStatus(dirHandle ? `📁 ${dirHandle.name}` : 'לא נבחרה תיקייה (Ctrl+Shift+O)');
}

function setStatus(text, isError = false) {
  const el = document.getElementById('file-status');
  el.textContent = text;
  el.title = text; // full text on hover when truncated
  el.classList.toggle('error', isError);
}

// ===== Undo / redo, clean =====
// Every change to the grid (a letter, a black cell, a deletion, cleaning the
// puzzle) is recorded as the grid before it, with the cursor and mode at the
// time, so undo returns to where the change was made. Loading a puzzle
// starts a fresh history.
const UNDO_LIMIT = 500;
const undoStack = [];
const redoStack = [];

function gridSnapshot() {
  return {
    cells: grid.map(row => row.map(c => (c.classList.contains('black') ? BLACK_CHAR : c.textContent))),
    row: currentRow,
    col: currentCol,
    mode,
  };
}

function sameCells(a, b) {
  return a.cells.every((row, r) => row.every((v, c) => v === b.cells[r][c]));
}

function applySnapshot(snap) {
  snap.cells.forEach((row, r) => row.forEach((v, c) => {
    const cell = grid[r][c];
    cell.classList.toggle('black', v === BLACK_CHAR);
    cell.textContent = v === BLACK_CHAR ? '' : v;
  }));
  syncMarks();
  mode = snap.mode;
  focusCell(snap.row, snap.col);
}

// Run a grid change; record it if it changed anything
function withUndo(change) {
  const before = gridSnapshot();
  change();
  syncMarks();
  if (sameCells(before, gridSnapshot())) return;
  undoStack.push(before);
  if (undoStack.length > UNDO_LIMIT) undoStack.shift();
  redoStack.length = 0;
}

function undo() {
  if (!undoStack.length) return;
  redoStack.push(gridSnapshot());
  applySnapshot(undoStack.pop());
}

function redo() {
  if (!redoStack.length) return;
  undoStack.push(gridSnapshot());
  applySnapshot(redoStack.pop());
}

function clearUndoHistory() {
  undoStack.length = 0;
  redoStack.length = 0;
}

// Clear every letter and black cell (the definitions stay); undoable
function cleanPuzzle() {
  withUndo(() => {
    for (const row of grid) {
      for (const cell of row) {
        cell.textContent = '';
        cell.classList.remove('black');
      }
    }
  });
  selectedClue = null;
  focusCell(0, 0);
  setStatus('התשבץ נוקה — Ctrl+Z מחזיר אותו');
}

// ----- Shortcut keys (instead of buttons) -----
// Ctrl+S save, Ctrl+O load, Ctrl+Shift+O folder, Ctrl+Delete clean, "?" the
// list of keys. Matched by physical key (e.code), so they also work on a
// Hebrew layout. Ctrl+Z / Ctrl+Y are handled in the grid (handleKeyDown), so
// the text editor keeps its own undo. Nothing fires while a dialog is open.
function setupShortcuts() {
  document.addEventListener('keydown', (e) => {
    if (document.querySelector('dialog[open]')) return;
    const editing = e.target.closest?.('input, textarea, [contenteditable="true"]');
    const ctrl = e.ctrlKey || e.metaKey;

    if (ctrl && !e.altKey && e.code === 'KeyS' && !e.shiftKey) {
      e.preventDefault();
      openSaveDialog();
    } else if (ctrl && !e.altKey && e.code === 'KeyO') {
      e.preventDefault();
      if (e.shiftKey) chooseFolder();
      else openLoadDialog();
    } else if (ctrl && !e.altKey && !e.shiftKey && e.code === 'KeyE' && !editing) {
      e.preventDefault();
      editActiveAnswers();
    } else if (ctrl && !e.altKey && !e.shiftKey && e.code === 'KeyI' && !editing && puzzleExtras.solution) {
      e.preventDefault();
      revealSelectedShape();
    } else if (ctrl && e.code === 'Delete' && !editing) {
      e.preventDefault();
      cleanPuzzle();
    } else if ((e.key === '?' || (e.code === 'Slash' && e.shiftKey)) && !ctrl && !editing) {
      e.preventDefault();
      document.getElementById('keys-dialog').showModal();
    }
  });

  const dialog = document.getElementById('keys-dialog');
  document.getElementById('keys-btn').addEventListener('click', () => dialog.showModal());
  dialog.addEventListener('close', refocusGrid);
  if (!FS_SUPPORTED) document.getElementById('keys-folder-row').hidden = true;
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
// The warning keeps its place in the dialog even when empty (only its visibility changes), so the buttons below don't move
function showSaveWarning(text) {
  const warning = document.getElementById('save-warning');
  warning.textContent = text;
  warning.classList.toggle('shown', !!text);
}

function setupSaveDialog() {
  const dialog = document.getElementById('save-dialog');
  const form = document.getElementById('save-form');
  const input = document.getElementById('save-name');
  const confirmBtn = document.getElementById('save-confirm');

  document.getElementById('save-cancel').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', refocusGrid);

  // Editing the name cancels a pending overwrite confirmation
  input.addEventListener('input', () => {
    showSaveWarning('');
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
          showSaveWarning(`הקובץ "${name}" כבר קיים.\nללחוץ שוב כדי להחליף אותו.`);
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
  showSaveWarning('');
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

// Pair each word of a row/column with its clue: run k ↔ clue k once every
// word end is marked; before that, a run gets a clue only when certain (see
// runClueRanges). Unmatched clues get an empty answer; unmatched runs an
// empty clue.
function buildWordEntries(kind, entries) {
  const count = kind === 'row' ? ROWS : COLS;
  const posLabel = (i) => (kind === 'row' ? String(i + 1) : HEBREW_LABELS[i]);
  const lineLabel = (i) => (kind === 'row' ? HEBREW_LABELS[i] : String(i + 1));

  const result = [];
  for (let i = 0; i < count; i++) {
    const cells = lineCells(kind, i);
    const runs = wordRuns(cells);
    const clues = entries?.[i]?.clues || [];
    const ranges = runClueRanges(kind, i, cells, runs, clues.length);
    const used = new Set();
    const words = runs.map((run, k) => {
      const r = ranges?.[k];
      const single = r && r.first[0] === r.first[1] && r.last[0] === r.last[1] && r.first[0] === r.last[0];
      if (single) used.add(r.first[0]);
      return withAnswers(kind, i, {
        clue: single ? clues[r.first[0]] : '',
        answer: cells.slice(run.start, run.end).map(cellChar).join(''),
        cells: `${posLabel(run.start)}-${posLabel(run.end - 1)}`,
      });
    });
    clues.forEach((clue, k) => {
      if (!used.has(k)) words.push(withAnswers(kind, i, { clue, answer: '', cells: '' }));
    });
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
    ...(puzzleExtras.solution ? { solution: puzzleExtras.solution, generated: puzzleExtras.generated } : {}),
  }, null, 2);
}

// ===== Local save (in this browser) =====
// The puzzle is kept in the browser's localStorage while it's being solved:
// every few seconds when something changed, and when the page is left. On
// the next visit it's restored, so anyone can stop and resume without a file
// or a server. (Saving to a file, Ctrl+S, is separate and unchanged.)
const LOCAL_SAVE_KEY = 'crossword.localSave';
const LOCAL_SAVE_EVERY = 3000;
let lastLocalSave = null;
let localSaveFailed = false;

function localSave() {
  const state = serializeState();
  if (state === lastLocalSave) return;
  try {
    localStorage.setItem(LOCAL_SAVE_KEY, JSON.stringify({
      savedAt: Date.now(), name: getLastName(), row: currentRow, col: currentCol, mode, state,
    }));
    lastLocalSave = state;
    localSaveFailed = false;
  } catch (err) {
    if (!localSaveFailed) reportError('לא ניתן לשמור את התשבץ בדפדפן', err);
    localSaveFailed = true;
  }
}

function setupLocalSave() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(LOCAL_SAVE_KEY)); } catch { /* none, or unreadable */ }
  if (saved?.state) {
    try {
      restoreState(JSON.parse(saved.state));
      if (saved.name) setLastName(saved.name);
      if (saved.mode === 'row' || saved.mode === 'col') { mode = saved.mode; updateModeIndicator(); }
      if (grid[saved.row]?.[saved.col]) focusCell(saved.row, saved.col);
      lastLocalSave = serializeState();
      const when = new Date(saved.savedAt).toLocaleString('he-IL', { dateStyle: 'short', timeStyle: 'short' });
      setStatus(`💾 ממשיכים מהשמירה בדפדפן (${when})`);
    } catch (err) {
      console.warn('Could not restore the local save:', err);
    }
  } else {
    lastLocalSave = serializeState();   // a blank page isn't worth saving until something changes
  }
  setInterval(localSave, LOCAL_SAVE_EVERY);
  window.addEventListener('pagehide', localSave);
  document.addEventListener('visibilitychange', () => { if (document.hidden) localSave(); });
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

  // A generated puzzle's solution (absent in newspaper puzzles)
  puzzleExtras = validSolution(data.solution)
    ? { solution: data.solution, generated: data.generated ?? null }
    : {};
  clearMarks();
  updateSolveButtons();

  // Restore definitions text
  const extractedText = document.getElementById('extracted-text');
  extractedText.textContent = data.definitions || '';
  restoreAnswers(data);
  updateDefinitions('list');

  // Reset cursor to top-right; a loaded puzzle starts a fresh undo history
  focusCell(0, 0);
  clearUndoHistory();
}

// ===== Answers for the collection (Ctrl+E) =====
// A clue's answers as they should go into the collection, when they differ
// from the grid: a fuller spelling than the grid has room for (אקורל →
// אקוורל), or more answers that fit the same clue (אבירם, דתן, קורח). Kept
// per clue (kind, line, clue text), saved as the word's "answers" in the
// file; the collection imports them instead of the grid's answer.
const clueAnswers = new Map(); // 'row|0|clue text' → ['אבירמ', 'דתנ', 'קורח']

function answersKey(kind, line, clue) {
  return `${kind}|${line}|${clue}`;
}

function withAnswers(kind, line, word) {
  const answers = word.clue && clueAnswers.get(answersKey(kind, line, word.clue));
  return answers ? { ...word, answers } : word;
}

// Comma-separated input → answers without final letters or spaces
function parseAnswers(text) {
  return [...new Set(text.split(/[,،]/).map(writtenForm).filter(Boolean))];
}

// An answer as normally written (as the collection keeps it): final letters,
// and where needed a space, hyphen, geresh or gershayim ("קב ונקי",
// "ג'מייקה"). A bare grid form gets a final letter. '' if not valid.
// (Same rules as written_form in generator/collection.py.)
function writtenForm(text) {
  let w = String(text).replace(/[׳`’]/g, "'").replace(/[״”]/g, '"').replace(/־/g, '-');
  w = w.trim().split(/\s+/).join(' ').replace(/\s*-\s*/g, '-');
  if (!/^[א-ת]['"א-ת]*(?:[ -][א-ת]['"א-ת]*)*$/.test(w)) return '';
  const grid = normalizeHebrew(w);
  if (grid.length < 2 || grid.length > 12) return '';
  return w === grid ? withFinalLetter(w) : w;
}

function restoreAnswers(data) {
  clueAnswers.clear();
  for (const [field, kind] of [['horizontal', 'row'], ['vertical', 'col']]) {
    (Array.isArray(data[field]) ? data[field] : []).forEach((entry, line) => {
      for (const word of entry?.words || []) {
        const answers = Array.isArray(word.answers) ? parseAnswers(word.answers.join(',')) : [];
        if (word.clue && answers.length) clueAnswers.set(answersKey(kind, line, word.clue), answers);
      }
    });
  }
}

// The grid's answer for a clue, if the clue's place in its line is known
function gridAnswerFor(kind, line, clue) {
  const entries = kind === 'row' ? parsedDefs?.rows : parsedDefs?.cols;
  const word = buildWordEntries(kind, entries)[line].words.find(w => w.clue === clue && w.answer);
  return word && !word.answer.includes(EMPTY_CHAR) ? word.answer : '';
}

let answersTarget = null; // { kind, line, clue } being edited

// Ctrl+E: the answers of the active clue (the bold one: the cursor's word, or
// a clue clicked in the list)
function editActiveAnswers() {
  if (puzzleExtras.solution) {
    setStatus('בתשבץ שנוצר במחשב אין תשובות לאוסף');
    return;
  }
  const el = document.querySelector('#definitions-list .def-clue.active');
  const entry = el?.closest('.def-entry');
  if (!el || !parsedDefs) {
    setStatus('אין הגדרה פעילה: הציבו את הסמן במילה, או לחצו על ההגדרה ברשימה');
    return;
  }
  const kind = entry.dataset.kind;
  const index = Number(entry.dataset.index);
  const k = [...entry.querySelectorAll('.def-clue')].indexOf(el);
  openAnswersDialog(kind, index, (kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[index].clues[k]);
}

function openAnswersDialog(kind, line, clue) {
  answersTarget = { kind, line, clue };
  const key = answersKey(kind, line, clue);
  const fromGrid = gridAnswerFor(kind, line, clue);
  const current = clueAnswers.get(key) || (fromGrid ? [fromGrid] : []);
  document.getElementById('answers-clue').textContent = clue;
  document.getElementById('answers-grid').textContent = fromGrid ? withFinalLetter(fromGrid) : '(עדיין לא מלאה)';
  document.getElementById('answers-input').value = current.map(writtenForm).join(', ');
  document.getElementById('answers-clear').hidden = !clueAnswers.has(key);
  document.getElementById('answers-dialog').showModal();
}

function setupAnswers() {
  const dialog = document.getElementById('answers-dialog');
  const input = document.getElementById('answers-input');
  dialog.addEventListener('close', () => {
    const { kind, line, clue } = answersTarget || {};
    answersTarget = null;
    if (kind && dialog.returnValue === 'ok') {
      const answers = parseAnswers(input.value);
      const fromGrid = gridAnswerFor(kind, line, clue);
      const key = answersKey(kind, line, clue);
      // Just the grid's own answer is no change
      if (answers.length && !(answers.length === 1 && answers[0] === withFinalLetter(fromGrid))) clueAnswers.set(key, answers);
      else clueAnswers.delete(key);
    } else if (kind && dialog.returnValue === 'clear') {
      clueAnswers.delete(answersKey(kind, line, clue));
    }
    dialog.returnValue = '';
    renderDefinitionsList();
    updateActiveDefinition();
    refocusGrid();
  });
}

// ===== Generated puzzles (🎲) =====
// The local helper (hint-server.py, POST /generate) builds a new puzzle: a
// black-cell pattern filled with answers from the collection of solved
// puzzles, each with one of its real clues (no AI). It arrives as definitions text plus the solution; the grid starts empty, as
// with a newspaper puzzle. The solution is kept and saved with the puzzle.
const GENERATE_URL = 'http://127.0.0.1:8765/generate'; // same helper as HINT_URL
let puzzleExtras = {}; // { solution, generated: { seed, date } } of a generated puzzle

// New definitions from the newspaper replace a generated puzzle's: forget its
// solution, so it isn't saved with the new puzzle (which would then count as
// generated and never be imported into the collection)
function endGeneratedPuzzle() {
  if (!puzzleExtras.solution) return;
  puzzleExtras = {};
  updateSolveButtons();
  if (/^generated-/.test(getLastName() || '')) setLastName(todayName());
}

function validSolution(rows) {
  return Array.isArray(rows) && rows.length === ROWS
    && rows.every(r => typeof r === 'string' && [...r].length === COLS && /^[א-ת.]+$/.test(r));
}

function puzzleHasContent() {
  return grid.some(row => row.some(cell => cell.textContent || cell.classList.contains('black')))
    || !!document.getElementById('extracted-text').textContent.trim();
}

function setupGenerate() {
  const button = document.getElementById('generate-btn');
  const dialog = document.getElementById('generate-dialog');
  button.addEventListener('click', () => {
    if (!puzzleHasContent()) {
      generatePuzzle();
      return;
    }
    dialog.returnValue = '';
    dialog.showModal();
  });
  dialog.addEventListener('close', () => {
    if (dialog.returnValue === 'ok') generatePuzzle();
    else refocusGrid();
  });
}

async function generatePuzzle() {
  const button = document.getElementById('generate-btn');
  const label = button.textContent;
  const started = Date.now();
  const seconds = () => Math.round((Date.now() - started) / 1000);
  const tick = () => {
    button.textContent = `⏳ ${seconds()} ש׳`;
    setStatus(`🎲 יוצר תשבץ חדש… ${seconds()} שניות (בדרך כלל כמה שניות)`);
  };
  button.disabled = true;
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const res = await fetch(GENERATE_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    if (!validSolution(data.solution) || typeof data.definitions !== 'string') {
      throw new Error('תשובה לא תקינה מהעוזר');
    }
    const date = new Date().toISOString().slice(0, 10);
    restoreState({
      version: 2,
      grid: Array(ROWS).fill(EMPTY_CHAR.repeat(COLS)),
      definitions: data.definitions,
      solution: data.solution,
      generated: { seed: data.seed, date, sources: data.sources || {}, shapes: data.shapes || {}, hints: data.hints || {}, revealed: [] },
    });
    // Save suggests a new name, so the previous puzzle's file isn't overwritten
    setLastName(`generated-${date}-${data.seed}.json`);
    setStatus(`🎲 נוצר תשבץ חדש (${seconds()} שניות) — בהצלחה!`);
  } catch (err) {
    // Network error: helper not running, or the page was opened as a file
    const offline = err instanceof TypeError;
    setStatus(location.protocol === 'file:'
      ? 'הדף נפתח כקובץ ולכן אינו יכול ליצור תשבץ — פתחו את http://127.0.0.1:8765'
      : offline
        ? 'העוזר המקומי לא פועל — הפעילו helper/startHint.sh'
        : `⚠️ יצירת התשבץ נכשלה: ${err.message}`, true);
  } finally {
    clearInterval(timer);
    button.textContent = label;
    button.disabled = false;
    refocusGrid();
  }
}

// ----- Solving aids (only for puzzles with a solution) -----
// ✔ בדוק marks wrong letters and wrong black cells in red; 🔤 / 📖 reveal the
// cursor's cell / word (purple). Reveals are undoable. A mark disappears as
// soon as its cell changes (typing, undo), so it never outlives its reason.
function solutionAt(r, c) {
  return [...puzzleExtras.solution[r]][c];
}

function setCellChar(cell, ch) {
  cell.classList.toggle('black', ch === BLACK_CHAR);
  cell.textContent = ch === BLACK_CHAR || ch === EMPTY_CHAR ? '' : ch;
}

function markCell(cell, kind) {
  cell.classList.remove('wrong', 'revealed');
  cell.classList.add(kind);
  cell.dataset.mark = cellChar(cell);   // the value the mark is about
}

function clearMarks() {
  for (const row of grid) {
    for (const cell of row) {
      cell.classList.remove('wrong', 'revealed');
      delete cell.dataset.mark;
    }
  }
}

// Drop the marks of cells that changed since they were marked
function syncMarks() {
  for (const row of grid) {
    for (const cell of row) {
      if (cell.dataset.mark !== undefined && cell.dataset.mark !== cellChar(cell)) {
        cell.classList.remove('wrong', 'revealed');
        delete cell.dataset.mark;
      }
    }
  }
}

function updateSolveButtons() {
  const box = document.getElementById('solve-buttons');
  const show = !!puzzleExtras.solution;
  // A generated puzzle's clues come from the collection and aren't imported:
  // nothing to fix, so the text view is read-only (as is the list, dblclick)
  document.getElementById('extracted-text').contentEditable = show ? 'false' : 'true';
  if (box.hidden === !show) return;
  box.hidden = !show;
  fitGrid(); // the row takes height from the grid
}

function checkPuzzle() {
  if (!puzzleExtras.solution) return;
  let wrong = 0;
  let missing = 0;
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const cell = grid[r][c];
      const want = solutionAt(r, c);
      const have = cellChar(cell);
      cell.classList.remove('wrong');
      if (have === EMPTY_CHAR) {
        if (want !== BLACK_CHAR) missing++;   // an unmarked black cell isn't missing
      } else if (have !== want) {
        markCell(cell, 'wrong');
        wrong++;
      }
    }
  }
  if (wrong) {
    setStatus(`✔ ${wrong} ${wrong === 1 ? 'תא שגוי מסומן' : 'תאים שגויים מסומנים'} באדום`
      + (missing ? ` · חסרות עוד ${missing} אותיות` : ''), true);
  } else if (missing) {
    setStatus(`✔ אין טעויות · חסרות עוד ${missing} אותיות`);
  } else {
    setStatus('🎉 התשבץ פתור — כל הכבוד!');
  }
}

// Write solution values into cells (one undo step) and mark them revealed
function revealCells(cells) {
  const changed = cells.filter(([r, c]) => cellChar(grid[r][c]) !== solutionAt(r, c));
  withUndo(() => changed.forEach(([r, c]) => setCellChar(grid[r][c], solutionAt(r, c))));
  changed.forEach(([r, c]) => markCell(grid[r][c], 'revealed'));
  updateActiveDefinition();
  return changed.length;
}

function revealLetter() {
  if (!puzzleExtras.solution) return;
  const black = solutionAt(currentRow, currentCol) === BLACK_CHAR;
  const n = revealCells([[currentRow, currentCol]]);
  setStatus(n ? (black ? '🔤 זה תא שחור' : '🔤 האות נחשפה') : '🔤 התא כבר נכון');
}

// ----- ✚ A crossing word (generated puzzles) -----
// The lightest aid: "this word is crossed by the 2nd word of column 7". It
// tells where the word lies (it passes through that column) without a letter.
// Each press names the next crossing word; the ones the solver has filled in
// most come first, since they are the most useful to lean on.

// The solution's words of a line: [{ start, end }] (2+ letters, in order)
function solutionRuns(kind, line) {
  const size = kind === 'row' ? COLS : ROWS;
  const runs = [];
  let start = -1;
  for (let p = 0; p <= size; p++) {
    const letter = p < size && (kind === 'row' ? solutionAt(line, p) : solutionAt(p, line)) !== BLACK_CHAR;
    if (letter && start < 0) start = p;
    if (!letter && start >= 0) {
      if (p - start >= 2) runs.push({ start, end: p });
      start = -1;
    }
  }
  return runs;
}

// The words crossing clue k of the line: [{ kind, line, k }]
function crossingsOf(kind, line, k) {
  const run = solutionRuns(kind, line)[k];
  if (!run) return [];
  const other = kind === 'row' ? 'col' : 'row';
  const out = [];
  for (let p = run.start; p < run.end; p++) {
    const j = solutionRuns(other, p).findIndex((r) => line >= r.start && line < r.end);
    if (j >= 0) out.push({ kind: other, line: p, k: j, at: line });
  }
  return out;
}

const ORDINALS = ['הראשונה', 'השנייה', 'השלישית', 'הרביעית', 'החמישית', 'השישית'];
let crossingShown = { key: '', seen: [] };

function revealCrossing() {
  if (!puzzleExtras.solution) return;
  const kind = mode === 'row' ? 'row' : 'col';
  const line = kind === 'row' ? currentRow : currentCol;
  const k = targetWordIndex(kind, line, lineCells(kind, line), kind === 'row' ? currentCol : currentRow);
  if (k < 0) { setStatus('✚ בחרו הגדרה ברשימה, או הציבו את הסמן על מילה', true); return; }
  const crossings = crossingsOf(kind, line, k);
  if (!crossings.length) { setStatus('✚ אין מילה שחוצה את המילה הזו', true); return; }
  // Filled letters in the crossing word: the more, the more useful
  const filled = (x) => {
    const run = solutionRuns(x.kind, x.line)[x.k];
    let n = 0;
    for (let p = run.start; p < run.end; p++) if (cellChar(x.kind === 'row' ? grid[x.line][p] : grid[p][x.line]) !== EMPTY_CHAR) n++;
    return n;
  };
  const key = `${kind}|${line}|${k}`;
  if (crossingShown.key !== key || crossingShown.seen.length >= crossings.length) crossingShown = { key, seen: [] };
  const next = crossings.filter((x) => !crossingShown.seen.includes(x.line))
    .sort((a, b) => filled(b) - filled(a) || a.line - b.line)[0];
  crossingShown.seen.push(next.line);
  const entry = (next.kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[next.line];
  const where = `${next.kind === 'row' ? 'בשורה' : 'בעמודה'} ${entry?.label ?? next.line + 1}`;
  const clue = entry?.clues?.[next.k];
  const n = crossingShown.seen.length;
  const more = crossings.length < 2 ? '' : ` · (${n}/${crossings.length}${n < crossings.length ? ', לחיצה נוספת: עוד אחת' : ''})`;
  setStatus(`✚ המילה נחצית עם ההגדרה ${ORDINALS[next.k] || `ה-${next.k + 1}`} ${where}${clue ? `: ${clue}` : ''}${more}`);
}

// ----- 📏 The answer's length and number of words (generated puzzles) -----
// "4", "2,4" (two words), "2-6" (hyphenated), sent by the helper with the
// puzzle; for a puzzle generated before that, the length from the solution.
function clueShape(kind, line, k) {
  const shape = puzzleExtras.generated?.shapes?.[`${kind}|${line}|${k}`];
  if (shape) return { shape, words: true };
  if (!puzzleExtras.solution) return null;
  // The k-th word of the line in the solution (words of 2+ letters, in order)
  const letters = Array.from({ length: kind === 'row' ? COLS : ROWS },
    (_, p) => (kind === 'row' ? solutionAt(line, p) : solutionAt(p, line)) !== BLACK_CHAR);
  const lengths = [];
  let run = 0;
  for (const isLetter of [...letters, false]) {
    if (isLetter) run++;
    else { if (run >= 2) lengths.push(run); run = 0; }
  }
  return lengths[k] ? { shape: String(lengths[k]), words: false } : null;
}

// As shown in a right-to-left line: "2,4" alone would read as one number,
// left to right, so the first word's count (2) must be kept on the right
function displayShape(shape) {
  return shape.replace(/[,-]/g, (m) => `\u200F${m}\u200F`);
}

function describeShape({ shape, words }) {
  const parts = shape.split(/[,-]/).map(Number);
  const total = parts.reduce((a, b) => a + b, 0);
  if (!words) return `${total} אותיות (מספר המילים לא ידוע בתשבץ שנוצר לפני התוספת)`;
  if (parts.length === 1) return `${total} אותיות, מילה אחת`;
  return `${parts.length} מילים, ${total} אותיות${shape.includes('-') ? ' (עם מקף)' : ''}`;
}

function revealShape(kind, line, k) {
  if (!puzzleExtras.solution) return;
  const shape = clueShape(kind, line, k);
  if (!shape) { setStatus('📏 האורך לא ידוע', true); return; }
  const g = puzzleExtras.generated || (puzzleExtras.generated = {});
  const key = `${kind}|${line}|${k}`;
  g.revealed = [...new Set([...(g.revealed || []), key])];
  renderDefinitionsList();
  updateActiveDefinition();
  setStatus(`📏 (${displayShape(shape.shape)}): ${describeShape(shape)}`);
}

// Ctrl+I and the "📏 אורך" button: the selected clue (clicked, or under the cursor)
function revealSelectedShape() {
  if (!puzzleExtras.solution) return;
  const kind = mode === 'row' ? 'row' : 'col';
  const line = kind === 'row' ? currentRow : currentCol;
  const k = targetWordIndex(kind, line, lineCells(kind, line), kind === 'row' ? currentCol : currentRow);
  if (k < 0) { setStatus('📏 בחרו הגדרה ברשימה, או הציבו את הסמן על מילה', true); return; }
  revealShape(kind, line, k);
}

// The solution's word through the cursor: in the current mode, or the other
// direction if the cell has no word that way. Includes the black cells at
// its ends (they are part of what a blank crossword hides).
function solutionWordAt(r, c) {
  if (solutionAt(r, c) === BLACK_CHAR) return null;
  for (const kind of mode === 'row' ? ['row', 'col'] : ['col', 'row']) {
    const at = (i) => (kind === 'row' ? [r, i] : [i, c]);
    const pos = kind === 'row' ? c : r;
    const isLetter = (i) => i >= 0 && i < 12 && solutionAt(...at(i)) !== BLACK_CHAR;
    let start = pos;
    let end = pos;
    while (isLetter(start - 1)) start--;
    while (isLetter(end + 1)) end++;
    if (end > start) {
      const cells = [];
      for (let i = Math.max(0, start - 1); i <= Math.min(11, end + 1); i++) cells.push(at(i));
      return { kind, cells };
    }
  }
  return null;
}

function revealWord() {
  if (!puzzleExtras.solution) return;
  const word = solutionWordAt(currentRow, currentCol);
  if (!word) {
    revealLetter();
    return;
  }
  if (word.kind !== mode) {
    mode = word.kind;
    updateModeIndicator();
  }
  const n = revealCells(word.cells);
  focusCell(currentRow, currentCol);
  setStatus(n ? '📖 המילה נחשפה' : '📖 המילה כבר נכונה');
}

// ----- 👎 Unwanted word -----
// The answer under the cursor doesn't belong in a puzzle (odd, archaic,
// non-standard): after a confirmation, the helper adds it to
// tools/unwanted-words, and later puzzles leave it out.
const UNWANTED_URL = 'http://127.0.0.1:8765/unwanted';
const FINAL_FORM = { 'מ': 'ם', 'נ': 'ן', 'צ': 'ץ', 'פ': 'ף', 'כ': 'ך' };
let unwantedWord = null;

function withFinalLetter(word) {
  return word.slice(0, -1) + (FINAL_FORM[word.slice(-1)] || word.slice(-1));
}

function askUnwanted() {
  if (!puzzleExtras.solution) return;
  const word = solutionWordAt(currentRow, currentCol);
  if (!word) {
    setStatus('👎 אין כאן מילה (זה תא שחור)');
    refocusGrid();
    return;
  }
  unwantedWord = word.cells.map(([r, c]) => solutionAt(r, c)).filter(ch => ch !== BLACK_CHAR).join('');
  document.getElementById('unwanted-word').textContent = withFinalLetter(unwantedWord);
  const dialog = document.getElementById('unwanted-dialog');
  dialog.returnValue = '';
  dialog.showModal();
}

async function sendUnwanted(word) {
  const shown = withFinalLetter(word);
  try {
    const res = await fetch(UNWANTED_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ word, seed: puzzleExtras.generated?.seed ?? null }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || res.statusText);
    setStatus(data.added
      ? `👎 „${shown}” נוספה למילים הלא רצויות — לא תופיע בתשבצים הבאים`
      : `👎 „${shown}” כבר ברשימת המילים הלא רצויות`);
  } catch (err) {
    setStatus(err instanceof TypeError
      ? 'העוזר המקומי לא פועל — הפעילו helper/startHint.sh'
      : `⚠️ ההוספה נכשלה: ${err.message}`, true);
  }
}

function setupSolving() {
  const actions = { 'check-btn': checkPuzzle, 'reveal-crossing-btn': revealCrossing, 'reveal-length-btn': revealSelectedShape, 'reveal-letter-btn': revealLetter, 'reveal-word-btn': revealWord };
  for (const [id, action] of Object.entries(actions)) {
    document.getElementById(id).addEventListener('click', () => {
      action();
      refocusGrid();
    });
  }
  document.getElementById('unwanted-btn')?.addEventListener('click', askUnwanted); // (the button may be commented out in index.html)
  const dialog = document.getElementById('unwanted-dialog');
  dialog.addEventListener('close', () => {
    if (dialog.returnValue === 'ok' && unwantedWord) sendUnwanted(unwantedWord);
    unwantedWord = null;
    refocusGrid();
  });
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
    const lengthBtn = e.target.closest('.def-length');
    if (lengthBtn) {
      revealShape(entry.dataset.kind, index, Number(lengthBtn.dataset.clue));
      refocusGrid();
      return;
    }
    const answersBtn = e.target.closest('.def-answers');
    if (answersBtn) {
      const kind = entry.dataset.kind;
      const clue = (kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[index].clues[Number(answersBtn.dataset.clue)];
      openAnswersDialog(kind, index, clue);
      return;
    }
    const clueEl = e.target.closest('.def-clue');
    if (clueEl) {
      const word = [...entry.querySelectorAll('.def-clue')].indexOf(clueEl);
      selectClue(entry.dataset.kind, index, word);
      copyClue(clueEl.textContent);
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
    if (!entryEl || !parsedDefs || e.target.closest('.def-clue.editing, .def-answers, .def-length')) return;
    const kind = entryEl.dataset.kind;
    const entry = (kind === 'row' ? parsedDefs.rows : parsedDefs.cols)[Number(entryEl.dataset.index)];
    if (entry.missing) {
      showTextRange(entry.zone);
      return;
    }
    const clueEl = e.target.closest('.def-clue');
    if (clueEl) {
      if (puzzleExtras.solution) return;   // generated: clues aren't edited
      const k = [...entryEl.querySelectorAll('.def-clue')].indexOf(clueEl);
      editClue(clueEl, entry.clueSpans[k], e);
    } else if (e.target.closest('.def-label')) {
      showTextRange(entry.span);
    }
  });
}

// A clicked clue goes to the clipboard too (to paste into a search, a
// dictionary or a hint site)
async function copyClue(text) {
  text = text.trim();
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    setStatus(`📋 הועתק: ${text}`);
  } catch {
    setStatus('⚠️ לא ניתן להעתיק ללוח בדפדפן הזה', true);
  }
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
          // A generated puzzle's clue: where it came from (newspaper puzzle, Wikipedia…)
          const source = puzzleExtras.generated?.sources?.[`${kind}|${i}|${k}`];
          c.title = (source ? `מקור: ${source}\n` : '') + 'לחיצה: בחירה לרמז והעתקה ללוח'
            + (puzzleExtras.solution ? '' : ' · לחיצה כפולה: עריכה');
          clues.appendChild(c);
          if (puzzleExtras.solution) {
            // Generated puzzles aren't imported (no ✍️); 📏 after the active
            // clue reveals its length, which then stays shown after the clue
            const key = `${kind}|${i}|${k}`;
            if (puzzleExtras.generated?.revealed?.includes(key)) {
              const shape = clueShape(kind, i, k);
              if (shape) {
                const tag = document.createElement('span');
                tag.className = 'def-shape';
                tag.textContent = ` (${displayShape(shape.shape)})`;
                tag.title = describeShape(shape);
                clues.appendChild(tag);
              }
            } else {
              const len = document.createElement('button');
              len.type = 'button';
              len.className = 'def-length';
              len.dataset.clue = String(k);
              len.textContent = '📏';
              len.title = 'אורך התשובה ומספר המילים (Ctrl+I)';
              clues.appendChild(len);
            }
            return;
          }
          // ✍️ after the active clue: the same as Ctrl+E (hidden on the other clues, by CSS)
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'def-answers';
          btn.dataset.clue = String(k);
          btn.textContent = '✍️';
          btn.title = 'תשובות לאוסף להגדרה זו (Ctrl+E)';
          clues.appendChild(btn);        });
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

// ----- Words <-> clues -----
// A line's runs (2+ non-black cells) hold its words in order, one clue per
// word. Once every word end is marked, run k holds word k. Before that a run
// may hold several words (maxWordsIn), or none, if the puzzle's rules allow
// it to be only black cells and lone letters (canBeWordless).
// For each run: the possible clue indices of its first and last word,
// as [lo, hi]. cursorRun (optional) is known to hold a word. null if the
// counts can't fit.
function runClueRanges(kind, lineIndex, cells, runs, clueCount, cursorRun = -1) {
  const R = runs.length;
  const C = clueCount;
  if (!C || !R) return null;
  const maxW = runs.map(r => maxWordsIn(kind, lineIndex, cells, r));
  const sum = (a, from, to) => a.slice(from, to).reduce((x, y) => x + y, 0);
  const fits = (minW) => sum(minW, 0, R) <= C && sum(maxW, 0, R) >= C;
  let minW = runs.map((r, i) => (i !== cursorRun && canBeWordless(kind, lineIndex, cells, r) ? 0 : 1));
  if (!fits(minW)) {
    // The line contradicts the rules (a missing clue, or a wrong cell):
    // fall back to "a run without two adjacent letters may hold no word"
    const hasPair = (run) => cells.slice(run.start + 1, run.end)
      .some((c, k) => c.textContent && cells[run.start + k].textContent);
    minW = runs.map((r, i) => (i === cursorRun || hasPair(r) ? 1 : 0));
    if (!fits(minW)) return null;
  }
  // Clue index of the first word of run i = number of words before it
  const firstIndex = (i) => [
    Math.max(sum(minW, 0, i), C - sum(maxW, i, R)),
    Math.min(sum(maxW, 0, i), C - sum(minW, i, R)),
  ];
  return runs.map((_, i) => {
    const after = firstIndex(i + 1);
    return { first: firstIndex(i), last: [after[0] - 1, after[1] - 1] };
  });
}

// The most words a run can hold: words of 2+ letters, each separated from
// the next by a cell that can be black (empty, not next to a black cell in
// the line, and allowed by the puzzle's rules - see leftoverRule).
function maxWordsIn(kind, lineIndex, cells, run) {
  const canBeBlack = (p) => !blackReason(kind, lineIndex, cells, p);
  // most[p] = most words in cells [p, run.end)
  const most = new Array(run.end + 2).fill(0);
  for (let p = run.end - 2; p >= run.start; p--) {
    let best = most[p + 1]; // no word starts at p
    for (let e = p + 2; e <= run.end; e++) {
      if (e === run.end) best = Math.max(best, 1);
      else if (canBeBlack(e)) best = Math.max(best, 1 + most[e + 1]);
    }
    most[p] = best;
  }
  return most[run.start];
}

// May a run be only black cells and lone letters? They alternate (no two adjacent blacks, no two adjacent letters,
// which would form a word), the cell next to a marked black is a letter, and
// each cell must pass the puzzle's rules (leftoverRule).
function canBeWordless(kind, lineIndex, cells, run) {
  const atStart = run.start === 0;
  const atEnd = run.end === cells.length;
  const ok = leftoverRule(kind, lineIndex, cells);
  const tryPattern = (firstBlack) => {
    for (let p = run.start; p < run.end; p++) {
      const black = ((p - run.start) % 2 === 0) === firstBlack;
      if (black && ((p === run.start && !atStart) || (p === run.end - 1 && !atEnd))) return false;
      if (!ok(p, black)) return false;
    }
    return true;
  };
  return tryPattern(true) || tryPattern(false);
}

// The clue index of the word at position pos of a line, when certain, and
// the rule that decided it (Hebrew, for the explanation): { index, reason }.
// index = -1 if not certain.
function clueAt(kind, lineIndex, cells, pos, clueCount) {
  const runs = wordRuns(cells);
  const i = runs.findIndex(run => pos >= run.start && pos < run.end);
  if (i < 0) return { index: -1, reason: 'התא אינו בבלוק של 2 תאים לפחות' };
  const ranges = runClueRanges(kind, lineIndex, cells, runs, clueCount, i);
  if (!ranges) return { index: -1, reason: 'מספר ההגדרות אינו מתאים לבלוקים בשורה' };
  const { first, last } = ranges[i];
  const known = ([lo, hi]) => lo === hi;
  const run = runs[i];
  if (known(first) && known(last) && first[0] === last[0]) {
    return { index: first[0], reason: 'בבלוק יש מקום למילה אחת בלבד' };
  }
  if (known(first) && pos - run.start < 2) return { index: first[0], reason: 'בתחילת הבלוק: זו המילה הראשונה בו' };
  if (known(last) && run.end - pos <= 2) return { index: last[0], reason: 'בסוף הבלוק: זו המילה האחרונה בו' };
  // A clue whose every possible placement covers this cell
  for (let k = first[0]; k <= last[1]; k++) {
    const loc = locateClue(kind, lineIndex, cells, runs, clueCount, k, i, false);
    if (!loc || loc.runIndex !== i) continue;
    const pl = wordPlacements(kind, lineIndex, cells, run, loc.inner);
    if (pl.length && pl.every(q => run.start + q.start <= pos && pos < run.start + q.start + q.len)) {
      return { index: k, reason: 'בכל המיקומים האפשריים של המילה, היא עוברת בתא הזה' };
    }
  }
  return { index: -1, reason: 'התא יכול להשתייך ליותר מהגדרה אחת' };
}

function clueIndexAt(kind, lineIndex, cells, pos, clueCount) {
  return clueAt(kind, lineIndex, cells, pos, clueCount).index;
}

// Which run holds clue `word`, and what is certain about its neighbors in
// that run: { run, inner } for wordPlacements, or null if not certain.
// cursorRun holds a word; if `word` is the cursor's own clue (preferCursor),
// it is in that run when several runs are possible.
function locateClue(kind, lineIndex, cells, runs, clueCount, word, cursorRun = -1, preferCursor = true) {
  const ranges = runClueRanges(kind, lineIndex, cells, runs, clueCount, cursorRun);
  if (!ranges) return null;
  let found = ranges
    .map((r, i) => ({ ...r, i }))
    .filter(r => r.first[0] <= word && word <= r.last[1]);
  if (found.length > 1 && preferCursor) found = found.filter(r => r.i === cursorRun);
  if (found.length !== 1) return null;
  const { first, last, i } = found[0];
  const isFirst = first[0] === word && first[1] === word;
  const isLast = last[0] === word && last[1] === word;
  return {
    run: runs[i],
    runIndex: i,
    inner: {
      start: !isFirst,
      end: !isLast,
      // Words certainly in this run before / after it: room to leave
      before: Math.max(0, word - first[1]),
      after: Math.max(0, last[0] - word),
    },
  };
}

// ----- Lines that break the rules -----
// A slight warning (red line label) when what's on the grid can't be right:
// returns a Hebrew reason, or '' if nothing is wrong that can be seen yet.
function lineProblem(kind, lineIndex) {
  const cells = lineCells(kind, lineIndex);
  const isBlack = (c) => !!c && c.classList.contains('black');
  for (let p = 1; p < cells.length; p++) {
    if (isBlack(cells[p]) && isBlack(cells[p - 1])) return 'שני תאים שחורים צמודים';
  }
  // A letter boxed in on all four sides belongs to no word
  const at = (r, c) => grid[r]?.[c] || null;
  const blackOrBorder = (r, c) => !at(r, c) || isBlack(at(r, c));
  for (let p = 0; p < cells.length; p++) {
    if (!cells[p].textContent) continue;
    const [r, c] = kind === 'row' ? [lineIndex, p] : [p, lineIndex];
    if ([[r - 1, c], [r + 1, c], [r, c - 1], [r, c + 1]].every(([y, x]) => blackOrBorder(y, x))) {
      return 'אות שאינה שייכת לאף מילה (מוקפת בתאים שחורים)';
    }
  }
  // More blocks that must hold a word than there are clues, or no room for them
  const clueCount = clueCountOf(kind, lineIndex);
  if (clueCount) {
    const runs = wordRuns(cells);
    const mustHold = runs.filter(r => !canBeWordless(kind, lineIndex, cells, r)).length;
    if (mustHold > clueCount) {
      return `יש בשורה לפחות ${mustHold} מילים, אך רק ${clueCount} הגדרות — תא שגוי, או הגדרה חסרה בטקסט`;
    }
    const room = runs.reduce((n, r) => n + maxWordsIn(kind, lineIndex, cells, r), 0);
    if (room < clueCount) {
      return `יש בשורה מקום לכל היותר ל-${room} מילים, אך ${clueCount} הגדרות — תא שגוי, או הגדרה עודפת בטקסט`;
    }
  }
  return '';
}

function markLineProblems() {
  const list = document.getElementById('definitions-list');
  for (const kind of ['row', 'col']) {
    const headers = document.querySelectorAll(kind === 'row' ? '#crossword-grid th.row-header' : '#crossword-grid th.col-header');
    headers.forEach((th, i) => {
      const reason = lineProblem(kind, i);
      th.classList.toggle('problem', !!reason);
      th.title = reason;
      const label = list.querySelector(`.def-entry[data-kind="${kind}"][data-index="${i}"] .def-label`);
      if (label) {
        label.classList.toggle('problem', !!reason);
        label.title = reason || (label.closest('.missing') ? '' : 'לחיצה כפולה: הצגת השורה בטקסט');
      }
    });
  }
}

function clueCountOf(kind, index) {
  return (kind === 'row' ? parsedDefs?.rows : parsedDefs?.cols)?.[index]?.clues?.length || 0;
}

function updateActiveDefinition() {
  updateModeIndicator(); // the 🔒 depends on the cursor's cell
  markLineProblems();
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
  // Jump to the word's first cell if its position is known; else to a cell
  // that can be the word's (not the line start: that cell certainly belongs to
  // the first clue, so syncSelectedClue would drop this selection at once)
  const cells = lineCells(kind, index);
  const count = clueCountOf(kind, index);
  const loc = locateClue(kind, index, cells, wordRuns(cells), count, word);
  const start = loc && !loc.inner.start ? loc.run.start : possibleCell(kind, index, cells, count, word);
  if (kind === 'row') focusCell(index, start);
  else focusCell(start, index);
}

// The first cell of the line that certainly belongs to clue `word`, else the
// first that may (no clue certain there); the line start if there's neither
function possibleCell(kind, index, cells, count, word) {
  const open = (p) => !cells[p].classList.contains('black');
  const owners = cells.map((_, p) => (open(p) ? clueIndexAt(kind, index, cells, p, count) : -2));
  const own = owners.indexOf(word);
  if (own >= 0) return own;
  const maybe = owners.indexOf(-1);
  return maybe >= 0 ? maybe : 0;
}

// Drop the selection when the cursor leaves its line, or moves onto a word
// that is certainly a different clue.
function syncSelectedClue() {
  if (!selectedClue) return;
  const kind = mode === 'row' ? 'row' : 'col';
  const index = kind === 'row' ? currentRow : currentCol;
  if (selectedClue.kind !== kind || selectedClue.index !== index) {
    selectedClue = null;
    return;
  }
  const cells = lineCells(kind, index);
  const cursorWord = clueIndexAt(kind, index, cells, kind === 'row' ? currentCol : currentRow, clueCountOf(kind, index));
  if (cursorWord >= 0 && cursorWord !== selectedClue.word) selectedClue = null;
}

function targetWordIndex(kind, index, cells, pos) {
  if (selectedClue && selectedClue.kind === kind && selectedClue.index === index) {
    return selectedClue.word;
  }
  return clueIndexAt(kind, index, cells, pos, clueCountOf(kind, index));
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

  // Which run of non-black cells holds the word (see runClueRanges)? Even in
  // its run, a word may not fill every cell: see wordPlacements.
  let pattern = '';
  let placements = [];
  let anchor = 'both';
  let offset = null;
  const cursorRun = selectedClue ? -1 : runs.findIndex(r => pos >= r.start && pos < r.end);
  const loc = locateClue(kind, lineIndex, cells, runs, entry.clues.length, wordIndex, cursorRun);
  if (loc) {
    const { run, inner } = loc;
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
    prepared: puzzleExtras.generated?.hints?.[`${kind}|${lineIndex}|${wordIndex}`] || null,
  };
}

// The puzzle's rules for cells left over beside a word in a line (see
// wordPlacements): leftoverOk(p, black) = may line cell p be black (black =
// true) or a letter standing alone in this line (black = false)?
function leftoverRule(kind, lineIndex, cells) {
  const isBlack = (cell) => !!cell && cell.classList.contains('black');
  return (p, black) => {
    if (black) return !blackReason(kind, lineIndex, cells, p, false);
    const [a, b] = crossingCells(kind, lineIndex, p);
    return (a && !isBlack(a)) || (b && !isBlack(b));
  };
}

// The two neighbors of line cell p in the crossing direction (null = border)
function crossingCells(kind, lineIndex, p) {
  const at = (r, c) => grid[r]?.[c] || null;
  return kind === 'row' ? [at(lineIndex - 1, p), at(lineIndex + 1, p)] : [at(p, lineIndex - 1), at(p, lineIndex + 1)];
}

// Why can't line cell p be black? '' if it can. inLine: also check its
// neighbors within the line (a word's own boundary checks skip this).
function blackReason(kind, lineIndex, cells, p, inLine = true) {
  const at = (r, c) => grid[r]?.[c] || null;
  const isBlack = (cell) => !!cell && cell.classList.contains('black');
  const blackOrBorder = (r, c) => !at(r, c) || isBlack(at(r, c));
  if (cells[p].textContent) return 'יש בו אות';
  const here = kind === 'row' ? 'בשורה' : 'בעמודה';
  const across = kind === 'row' ? 'בעמודה' : 'בשורה';
  if (inLine && (isBlack(cells[p - 1]) || isBlack(cells[p + 1]))) return `צמוד לתא שחור ${here}`;
  const [a, b] = crossingCells(kind, lineIndex, p);
  if (isBlack(a) || isBlack(b)) return `צמוד לתא שחור ${across}`;
  // Would a neighboring letter be boxed in (black / border on all four
  // sides)? Then it would belong to no word.
  const [r, c] = kind === 'row' ? [lineIndex, p] : [p, lineIndex];
  const neighbors = kind === 'row' ? [[r - 1, c], [r + 1, c]] : [[r, c - 1], [r, c + 1]];
  const boxes = neighbors.some(([y, x]) => at(y, x) && [[y - 1, x], [y + 1, x], [y, x - 1], [y, x + 1]]
    .every(([yy, xx]) => (yy === r && xx === c) || blackOrBorder(yy, xx)));
  if (boxes) return 'היה מבודד אות שכנה מכל הצדדים';
  return '';
}

// Where can the word lie within its run of non-black cells? It may stop
// short of the run's ends, leaving cells that must follow the puzzle's rules:
// - no two black cells are adjacent (in either direction), so the leftover
//   cells alternate black / letter, starting with black next to the word -
//   and, next to a marked black cell, ending with a letter (even count);
// - a leftover black cell holds no letter, has no black crossing neighbor,
//   and doesn't box in a crossing neighbor (a letter needs a word);
// - a leftover letter stands alone in this line, so it must belong to a
//   crossing word: not black (or the border) on both crossing sides.
// inner.start / inner.end: the run may hold other words before / after this
// one, so the word may also stop at a cell that can be black (empty, no
// black crossing neighbor). If inner.before / inner.after other words surely
// share the run, it must leave room for them: a black cell + 2 letters each.
// Returns [{ start, len }] relative to run.start; a word has >= 2 letters.
function wordPlacements(kind, lineIndex, cells, run, inner = {}) {
  const leftoverOk = leftoverRule(kind, lineIndex, cells);
  // Cells [from, to) left over beside a word; nextToWord = the cell touching it
  const sideOk = (from, to, nextToWord) => {
    for (let p = from; p < to; p++) {
      if (!leftoverOk(p, Math.abs(p - nextToWord) % 2 === 0)) return false;
    }
    return true;
  };
  const startFixed = run.start > 0;
  const endFixed = run.end < cells.length;
  const roomBefore = 3 * (inner.before || 0);
  const roomAfter = 3 * (inner.after || 0);
  const startOk = (s) => {
    if (inner.start) {
      return s === run.start ? roomBefore === 0 : s - run.start >= roomBefore && leftoverOk(s - 1, true);
    }
    if (s === run.start) return true;
    // After a marked black the leftover starts with a letter: even length
    return (!startFixed || (s - run.start) % 2 === 0) && sideOk(run.start, s, s - 1);
  };
  const endOk = (e) => {
    if (inner.end) {
      return e === run.end ? roomAfter === 0 : run.end - e >= roomAfter && leftoverOk(e, true);
    }
    if (e === run.end) return true;
    return (!endFixed || (run.end - e) % 2 === 0) && sideOk(e, run.end, e);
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
  if (ctx.prepared) {
    // A generated puzzle's prepared hints (tools/write-hints.py): no live call
    hint = { ...ctx, level: sameWord ? Math.min(3, hint.level + 1) : 1 };
    renderHint();
    return;
  }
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
          ? 'הדף נפתח כקובץ, ולכן אינו יכול לבקש רמזים.\nהפעילו helper/startHint.sh ופתחו את:\nhttp://127.0.0.1:8765/puzzle/'
          : offline
            ? 'עוזר הרמזים לא פועל. הפעילו במחשב זה (מתיקיית הפרויקט):\nhelper/startHint.sh'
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
  if (hint.prepared) {
    const [nudge, strong] = hint.prepared;
    const lines = [`💡 ${nudge}`];
    if (hint.level >= 2) lines.push(`💡💡 ${strong}`);
    lines.push(hint.level < 2
      ? 'לחיצה נוספת על 💡 = רמז חזק יותר (1/2)'
      : 'עוד עזרה: ✚ חוצה · 📏 אורך · 🔤 גלה אות · 📖 גלה מילה');
    showHint({ title, text: lines.join('\n') });
    return;
  }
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
