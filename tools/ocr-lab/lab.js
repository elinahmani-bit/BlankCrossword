// OCR lab: compare image preprocessing, Tesseract models and post-OCR
// correction on one image of the definitions, against the correct clues of a
// saved puzzle. Isolated from the app; see index.html for how to open it.
'use strict';

const $ = (id) => document.getElementById(id);

// ----- What can be tried -----
// Preprocessing presets. scale: upscaling factor; gray: grayscale; stretch:
// contrast stretch (1%-99%); sharpen: unsharp mask; binarize: 'otsu' (one
// threshold for the image) or 'sauvola' (a threshold per neighbourhood, for
// uneven light); pad: white border in pixels.
const PRESETS = [
  { id: 'app', name: 'כמו באפליקציה (הגדלה ×2)', scale: 2, checked: true },
  { id: 'gray3', name: 'אפור + ניגודיות, ×3', scale: 3, gray: true, stretch: true, pad: 20, checked: true },
  { id: 'otsu3', name: 'שחור-לבן (Otsu), ×3', scale: 3, gray: true, stretch: true, binarize: 'otsu', pad: 20, checked: true },
  { id: 'sauvola3', name: 'שחור-לבן מקומי (Sauvola), ×3', scale: 3, gray: true, stretch: true, binarize: 'sauvola', pad: 20, checked: true },
  { id: 'sharp3', name: 'חידוד + Otsu, ×3', scale: 3, gray: true, stretch: true, sharpen: true, binarize: 'otsu', pad: 20 },
  { id: 'otsu2', name: 'שחור-לבן (Otsu), ×2', scale: 2, gray: true, stretch: true, binarize: 'otsu', pad: 20 },
  { id: 'otsu4', name: 'שחור-לבן (Otsu), ×4', scale: 4, gray: true, stretch: true, binarize: 'otsu', pad: 20 },
];

const MODELS = {
  default: { name: 'best_int (באפליקציה)', options: {} },
  best: {
    name: 'tessdata_best',
    options: { langPath: 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main', gzip: false, cachePath: 'tessdata_best' },
  },
  fast: {
    name: 'tessdata_fast',
    options: { langPath: 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main', gzip: false, cachePath: 'tessdata_fast' },
  },
};

// Letters print OCR confuses in Hebrew; the post-OCR correction tries these
const CONFUSABLE = ['רדך', 'החת', 'וזןי', 'בכ', 'סם', 'עצ', 'גנ', 'טמ', 'פף'];
const FINAL_OF = { 'כ': 'ך', 'מ': 'ם', 'נ': 'ן', 'פ': 'ף', 'צ': 'ץ' };
const REGULAR_OF = Object.fromEntries(Object.entries(FINAL_OF).map(([r, f]) => [f, r]));
const PREFIXES = ['ו', 'ה', 'ב', 'ל', 'מ', 'ש', 'כ', 'וה', 'וב', 'ול', 'ומ', 'וש', 'שה', 'שב', 'של', 'מה', 'לה', 'בה', 'כש', 'וכ'];

let image = null;      // the input image
let ref = null;        // { name, rows, cols }: the correct clues per line
let dict = null;       // word → frequency, for the post-OCR correction
const workers = {};    // model → Tesseract worker
let results = [];

// ----- Input -----
function setImage(blob) {
  const img = new Image();
  img.onload = () => {
    image = img;
    $('preview').src = img.src;
    $('preview').hidden = false;
    setStatus(`תמונה: ${img.naturalWidth}×${img.naturalHeight}`);
    updateRunButton();
  };
  img.src = URL.createObjectURL(blob);
}

function setupInput() {
  document.addEventListener('paste', (e) => {
    const item = [...e.clipboardData.items].find((i) => i.type.startsWith('image/'));
    if (item) setImage(item.getAsFile());
  });
  const drop = $('drop');
  drop.addEventListener('dragover', (e) => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', (e) => {
    e.preventDefault();
    drop.classList.remove('over');
    const file = [...e.dataTransfer.files].find((f) => f.type.startsWith('image/'));
    if (file) setImage(file);
  });
  $('image-file').addEventListener('change', (e) => e.target.files[0] && setImage(e.target.files[0]));

  $('ref-file').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      const parsed = parseDefinitions(data.definitions || '');
      const clues = (entries) => entries.map((en) => (en.missing ? [] : en.clues.map(norm)));
      ref = { name: file.name.replace(/\.json$/, ''), rows: clues(parsed.rows), cols: clues(parsed.cols) };
      const count = [...ref.rows, ...ref.cols].flat().length;
      $('ref-info').textContent = `${ref.name}: ${count} הגדרות`;
      dict = null;   // rebuilt without this puzzle's own clues
      updateRunButton();
    } catch (err) {
      $('ref-info').textContent = `לא ניתן לקרוא: ${err.message}`;
    }
  });

  $('synthetic').addEventListener('click', () => {
    if (!ref) { $('ref-info').textContent = 'קודם טענו תשבץ שמור'; return; }
    syntheticImage(referenceText()).toBlob(setImage);
  });
}

function updateRunButton() {
  $('run').disabled = !image || !ref;
}

function setStatus(text) {
  $('status').textContent = text;
}

// The correct definitions as one text, in the newspaper's layout
function referenceText() {
  const part = (title, entries, label) => `${title}: ` + entries.map((clues, i) => `${label(i)}. ${clues.join(' / ')}`).join(', ') + '.';
  return part('אופקי', ref.rows, (i) => 'אבגדהוזחטיכל'[i]) + '\n' + part('אנכי', ref.cols, (i) => String(i + 1));
}

// For trying the lab without a screenshot: the text drawn like a newspaper
// column, small and a little blurred (as when the page is zoomed out)
function syntheticImage(text) {
  const width = 640;
  const size = 15;
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  ctx.font = `${size}px Arial`;
  const lines = [];
  for (const para of text.split('\n')) {
    let line = '';
    for (const word of para.split(' ')) {
      const next = line ? `${line} ${word}` : word;
      if (ctx.measureText(next).width > width - 20 && line) { lines.push(line); line = word; } else line = next;
    }
    lines.push(line, '');
  }
  canvas.width = width;
  canvas.height = lines.length * (size + 5) + 20;
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = '#222';
  ctx.font = `${size}px Arial`;
  ctx.direction = 'rtl';
  ctx.textAlign = 'right';
  lines.forEach((l, i) => ctx.fillText(l, width - 10, size + 9 + i * (size + 5)));
  // Down to 60%: about 9px text, as on a zoomed-out page
  const small = document.createElement('canvas');
  small.width = Math.round(width * 0.6);
  small.height = Math.round(canvas.height * 0.6);
  small.getContext('2d').drawImage(canvas, 0, 0, small.width, small.height);
  return small;
}

// ----- Preprocessing -----
function preprocess(img, p) {
  const w = Math.round(img.naturalWidth * p.scale);
  const h = Math.round(img.naturalHeight * p.scale);
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(img, 0, 0, w, h);
  if (!p.gray) return pad(canvas, p.pad);

  const data = ctx.getImageData(0, 0, w, h);
  const px = data.data;
  let g = new Float32Array(w * h);
  for (let i = 0; i < g.length; i++) g[i] = 0.299 * px[4 * i] + 0.587 * px[4 * i + 1] + 0.114 * px[4 * i + 2];
  if (mean(g) < 128) g = g.map((v) => 255 - v);          // light text on dark: invert
  if (p.stretch) stretch(g);
  if (p.sharpen) g = sharpen(g, w, h);
  if (p.binarize === 'otsu') {
    const t = otsu(g);
    g = g.map((v) => (v > t ? 255 : 0));
  } else if (p.binarize === 'sauvola') {
    g = sauvola(g, w, h, Math.round(12 * p.scale), 0.2);
  }
  for (let i = 0; i < g.length; i++) {
    const v = Math.max(0, Math.min(255, g[i]));
    px[4 * i] = px[4 * i + 1] = px[4 * i + 2] = v;
    px[4 * i + 3] = 255;
  }
  ctx.putImageData(data, 0, 0);
  return pad(canvas, p.pad);
}

function mean(g) {
  let s = 0;
  for (const v of g) s += v;
  return s / g.length;
}

function stretch(g) {
  const hist = new Uint32Array(256);
  for (const v of g) hist[Math.max(0, Math.min(255, v | 0))]++;
  const at = (q) => {
    let n = 0;
    for (let i = 0; i < 256; i++) { n += hist[i]; if (n >= q * g.length) return i; }
    return 255;
  };
  const lo = at(0.01);
  const hi = at(0.99);
  if (hi <= lo) return;
  for (let i = 0; i < g.length; i++) g[i] = ((g[i] - lo) * 255) / (hi - lo);
}

function sharpen(g, w, h) {
  const out = new Float32Array(g.length);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let s = 0;
      let n = 0;
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const yy = y + dy;
          const xx = x + dx;
          if (yy >= 0 && yy < h && xx >= 0 && xx < w) { s += g[yy * w + xx]; n++; }
        }
      }
      const i = y * w + x;
      out[i] = g[i] + 1.0 * (g[i] - s / n);
    }
  }
  return out;
}

function otsu(g) {
  const hist = new Float64Array(256);
  for (const v of g) hist[Math.max(0, Math.min(255, v | 0))]++;
  const total = g.length;
  let sum = 0;
  for (let i = 0; i < 256; i++) sum += i * hist[i];
  let sumB = 0;
  let wB = 0;
  let best = 0;
  let t = 127;
  for (let i = 0; i < 256; i++) {
    wB += hist[i];
    if (!wB) continue;
    const wF = total - wB;
    if (!wF) break;
    sumB += i * hist[i];
    const between = wB * wF * (sumB / wB - (sum - sumB) / wF) ** 2;
    if (between > best) { best = between; t = i; }
  }
  return t;
}

function sauvola(g, w, h, r, k) {
  // Integral images of the values and their squares
  const W = w + 1;
  const s1 = new Float64Array(W * (h + 1));
  const s2 = new Float64Array(W * (h + 1));
  for (let y = 0; y < h; y++) {
    let a = 0;
    let b = 0;
    for (let x = 0; x < w; x++) {
      const v = g[y * w + x];
      a += v;
      b += v * v;
      s1[(y + 1) * W + x + 1] = s1[y * W + x + 1] + a;
      s2[(y + 1) * W + x + 1] = s2[y * W + x + 1] + b;
    }
  }
  const out = new Float32Array(g.length);
  for (let y = 0; y < h; y++) {
    const y0 = Math.max(0, y - r);
    const y1 = Math.min(h, y + r + 1);
    for (let x = 0; x < w; x++) {
      const x0 = Math.max(0, x - r);
      const x1 = Math.min(w, x + r + 1);
      const n = (y1 - y0) * (x1 - x0);
      const sum = s1[y1 * W + x1] - s1[y0 * W + x1] - s1[y1 * W + x0] + s1[y0 * W + x0];
      const sq = s2[y1 * W + x1] - s2[y0 * W + x1] - s2[y1 * W + x0] + s2[y0 * W + x0];
      const m = sum / n;
      const sd = Math.sqrt(Math.max(0, sq / n - m * m));
      out[y * w + x] = g[y * w + x] > m * (1 + k * (sd / 128 - 1)) ? 255 : 0;
    }
  }
  return out;
}

function pad(canvas, size) {
  if (!size) return canvas;
  const out = document.createElement('canvas');
  out.width = canvas.width + 2 * size;
  out.height = canvas.height + 2 * size;
  const ctx = out.getContext('2d');
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, out.width, out.height);
  ctx.drawImage(canvas, size, size);
  return out;
}

// ----- Post-OCR correction -----
// Words the OCR got wrong are often one confusable letter away from a real
// word (ד/ר, ה/ח, ו/ז/ן...), or have a final letter in the wrong place. A
// word not in the dictionary is replaced by the most frequent dictionary word
// that such changes reach, if any.
async function loadDictionary() {
  const words = new Map();
  const freqText = await (await fetch('../../data/he_freq_50k.txt')).text();
  for (const line of freqText.split('\n')) {
    const [w, n] = line.trim().split(/\s+/);
    if (w && /^[א-ת]+$/.test(w)) words.set(w, Number(n) || 1);
  }
  // Clue words of the collection (the newspaper's own vocabulary), except this puzzle's
  try {
    const tsv = await (await fetch('../../data/collection.tsv')).text();
    for (const line of tsv.split('\n').slice(1)) {
      const [answer, clue, , where] = line.split('\t');
      if (!clue || (where || '').startsWith(ref.name)) continue;
      for (const w of `${clue} ${answer}`.match(/[א-ת]+/g) || []) words.set(w, Math.max(words.get(w) || 0, 200));
    }
  } catch { /* the frequency list alone */ }
  return words;
}

function known(w) {
  if (dict.has(w)) return dict.get(w);
  for (const p of PREFIXES) {
    if (w.length - p.length >= 2 && w.startsWith(p) && dict.has(w.slice(p.length))) return dict.get(w.slice(p.length)) / 4;
  }
  return 0;
}

// Final letters where Hebrew writes them: regular inside a word, final at its end
function fixFinals(w) {
  const inner = [...w.slice(0, -1)].map((c) => REGULAR_OF[c] || c).join('');
  const last = w.slice(-1);
  return inner + (FINAL_OF[last] || last);
}

function variants(w, depth) {
  const out = new Set();
  const step = (word) => {
    const found = [];
    [...word].forEach((c, i) => {
      for (const set of CONFUSABLE) {
        if (!set.includes(c)) continue;
        for (const d of set) if (d !== c) found.push(word.slice(0, i) + d + word.slice(i + 1));
      }
    });
    return found;
  };
  let level = [w, fixFinals(w)];
  for (let n = 0; n < depth; n++) {
    level = level.flatMap(step).map(fixFinals);
    level.forEach((v) => out.add(v));
  }
  out.add(fixFinals(w));
  out.delete(w);
  return out;
}

function fixWord(w) {
  if (w.length < 2 || known(w)) return w;
  let best = w;
  let score = 20;              // a candidate must be at least this common
  for (const v of variants(w, w.length >= 5 ? 2 : 1)) {
    const s = known(v);
    if (s > score) { best = v; score = s; }
  }
  return best;
}

// The "/" between two clues, misread as "!", "|", "l", "1" or a lone "ו"
// (ו is never a word by itself; the label "ו." has a dot, and follows a comma)
const SLASH = /(^|[^,\s])(\s+)([!|l1]|ו(?![.,]))(\s+)/gm;

function fixText(text) {
  const fixes = [];
  let out = text.replace(SLASH, (all, before, s1, mark, s2) => {
    fixes.push([mark, '/']);
    return `${before}${s1}/${s2}`;
  });
  out = out.replace(/[א-ת]+/g, (w) => {
    const f = fixWord(w);
    if (f !== w) fixes.push([w, f]);
    return f;
  });
  return { text: out, fixes };
}

// ----- Scoring -----
function norm(s) {
  return String(s).replace(/\s+/g, ' ').trim();
}

function distance(a, b) {
  const m = a.length;
  const n = b.length;
  let prev = Array.from({ length: n + 1 }, (_, j) => j);
  for (let i = 1; i <= m; i++) {
    const cur = [i];
    for (let j = 1; j <= n; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[n];
}

// Compare the OCR text's clues, line by line, with the correct ones
function evaluate(text) {
  const parsed = parseDefinitions(text);
  let exact = 0;
  let total = 0;
  let edits = 0;
  let chars = 0;
  let labels = 0;
  const lines = [];
  for (const [kind, refLines] of [['rows', ref.rows], ['cols', ref.cols]]) {
    refLines.forEach((want, i) => {
      const entry = parsed[kind][i];
      if (!entry.missing) labels++;
      const got = entry.missing ? [] : entry.clues.map(norm);
      want.forEach((clue, k) => {
        total++;
        chars += clue.length;
        if (got[k] === clue) exact++;
        edits += distance(clue, got[k] || '');
      });
      got.slice(want.length).forEach((extra) => { edits += extra.length; });
      lines.push({ label: kind === 'rows' ? 'אבגדהוזחטיכל'[i] : String(i + 1), want, got, missing: entry.missing });
    });
  }
  return { exact: exact / total, cer: edits / chars, labels, lines };
}

// ----- Running -----
async function getWorker(model) {
  if (!workers[model]) {
    setStatus(`טוען את המודל ${MODELS[model].name}…`);
    workers[model] = await Tesseract.createWorker('heb', 1, {
      ...MODELS[model].options,
      logger: (m) => {
        if (m.status === 'recognizing text') setStatus(`מזהה (${MODELS[model].name})… ${Math.round(m.progress * 100)}%`);
      },
    });
  }
  return workers[model];
}

async function run() {
  const presets = PRESETS.filter((p) => $(`preset-${p.id}`).checked);
  const models = [...document.querySelectorAll('input[name=model]:checked')].map((i) => i.value);
  const psm = $('psm').value;
  if (!presets.length || !models.length) { setStatus('בחרו לפחות עיבוד אחד ומודל אחד'); return; }
  $('run').disabled = true;
  results = [];
  renderResults();
  try {
    if ($('postfix').checked && !dict) {
      setStatus('טוען מילון…');
      dict = await loadDictionary();
    }
    for (const p of presets) {
      const canvas = preprocess(image, p);
      for (const model of models) {
        const worker = await getWorker(model);
        await worker.setParameters({ tessedit_pageseg_mode: psm });
        const t0 = performance.now();
        const { data } = await worker.recognize(canvas);
        const seconds = (performance.now() - t0) / 1000;
        const base = { preset: p, model, canvas, seconds, text: data.text };
        results.push({ ...base, fixed: false, fixes: [], ...evaluate(data.text) });
        if ($('postfix').checked) {
          const { text, fixes } = fixText(data.text);
          results.push({ ...base, text, fixed: true, fixes, ...evaluate(text) });
        }
        renderResults();
      }
    }
    setStatus(`הסתיים: ${results.length} תוצאות`);
  } catch (err) {
    console.error(err);
    setStatus(`שגיאה: ${err.message || err}`);
  } finally {
    $('run').disabled = false;
  }
}

// ----- Display -----
const pct = (x) => `${(100 * x).toFixed(1)}%`;

function renderResults() {
  const body = $('results');
  body.replaceChildren();
  const bestExact = Math.max(...results.map((r) => r.exact));
  const bestCer = Math.min(...results.map((r) => r.cer));
  results.forEach((r, i) => {
    const tr = document.createElement('tr');
    const cells = [r.preset.name, MODELS[r.model].name, r.fixed ? `✔ (${r.fixes.length})` : '',
      pct(r.exact), (100 * r.cer).toFixed(1), `${r.labels}/24`, `${r.seconds.toFixed(1)} ש׳`];
    cells.forEach((text, k) => {
      const td = document.createElement('td');
      td.textContent = text;
      if ((k === 3 && r.exact === bestExact) || (k === 4 && r.cer === bestCer)) td.className = 'best';
      tr.append(td);
    });
    tr.addEventListener('click', () => {
      body.querySelectorAll('tr').forEach((x) => x.classList.remove('sel'));
      tr.classList.add('sel');
      showDetail(r);
    });
    body.append(tr);
  });
}

// The OCR clue against the correct one: <del> what's missing, <ins> what's extra
function diffHtml(want, got) {
  const a = [...want];
  const b = [...got];
  const m = a.length;
  const n = b.length;
  const L = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  }
  const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  let out = '';
  let i = 0;
  let j = 0;
  while (i < m || j < n) {
    if (i < m && j < n && a[i] === b[j]) { out += esc(a[i]); i++; j++; } else if (j < n && (i === m || L[i][j + 1] >= L[i + 1][j])) {
      out += `<ins>${esc(b[j])}</ins>`; j++;
    } else { out += `<del>${esc(a[i])}</del>`; i++; }
  }
  return out;
}

function showDetail(r) {
  const box = $('detail');
  box.hidden = false;
  box.replaceChildren();
  const h = document.createElement('h2');
  h.textContent = `${r.preset.name} · ${MODELS[r.model].name}${r.fixed ? ' · עם תיקון' : ''}`;
  const img = document.createElement('img');
  img.src = r.canvas.toDataURL();
  img.title = 'התמונה כפי שנשלחה ל-OCR';
  box.append(h, img);

  if (r.fixes.length) {
    const p = document.createElement('p');
    p.innerHTML = '<b>תיקונים:</b> ' + r.fixes.map(([a, b]) => `<span class="fix">${a} ← ${b}</span>`).join(' · ');
    box.append(p);
  }

  const grid = document.createElement('div');
  grid.className = 'cmp';
  grid.innerHTML = '<div class="h">שורה</div><div class="h">נכון</div><div class="h">OCR (<del>חסר</del> <ins>מיותר</ins>)</div>';
  for (const line of r.lines) {
    const n = Math.max(line.want.length, line.got.length);
    const wrong = line.missing || line.want.length !== line.got.length || line.want.some((c, k) => c !== line.got[k]);
    const cls = wrong ? ' class="bad"' : '';
    const want = line.want.join(' / ').replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const got = line.missing ? '<del>(השורה לא זוהתה)</del>'
      : Array.from({ length: n }, (_, k) => diffHtml(line.want[k] || '', line.got[k] || '')).join(' / ');
    grid.insertAdjacentHTML('beforeend', `<div${cls}>${line.label}</div><div${cls}>${want}</div><div${cls}>${got}</div>`);
  }
  box.append(grid);

  const details = document.createElement('details');
  details.innerHTML = '<summary>הטקסט המלא שזוהה</summary>';
  const pre = document.createElement('pre');
  pre.textContent = r.text;
  details.append(pre);
  box.append(details);
}

function setup() {
  for (const p of PRESETS) {
    const label = document.createElement('label');
    label.innerHTML = `<input type="checkbox" id="preset-${p.id}"${p.checked ? ' checked' : ''}> ${p.name}`;
    $('presets').append(label);
  }
  $('presets').insertAdjacentHTML('afterbegin', '<b>עיבוד:</b>');
  setupInput();
  $('run').addEventListener('click', run);
}

setup();
