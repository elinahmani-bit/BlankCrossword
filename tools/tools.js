// 🛠 Tools: run write-hints and review-answers from the browser, through the
// local helper (hint-server.py, POST /collection: run, progress, stop). The
// helper runs the same command as in a terminal, one run at a time (shared
// with ▶ in 📚's waiting view); its output shows here line by line.
'use strict';

const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const NAMES = { hints: '💡 רמזים מוכנים', review: '🔤 הצעות כתיב', wikidata: '🧭 מועמדים מוויקינתונים',
  wikipedia: '📥 ערכים מוויקיפדיה' };
const KEY = 'tools-form';

const $ = (id) => document.getElementById(id);
let seen = 0;            // log lines shown
let status = 'idle';
let timer = null;

async function api(body) {
  const res = await fetch(API, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `שגיאה ${res.status}`);
  return data;
}

// 🧭 one checkbox per category (with its current count); none ticked, or "all": every category
function wikidataChecks(cats) {
  const box = $('wikidata-categories');
  const ticked = new Set([...box.querySelectorAll('input:checked')].map((x) => x.value));
  box.replaceChildren(...cats.map((c) => {
    const label = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.value = c.category;
    box.checked = ticked.has(c.category);
    box.disabled = status === 'running';
    box.addEventListener('change', () => { $('wikidata-all').checked = !$('wikidata-categories').querySelector('input:checked'); });
    const n = document.createElement('span');
    n.className = 'n';
    n.textContent = `(${c.count.toLocaleString('he')})`;
    label.append(box, ` ${c.category} `, n);
    return label;
  }));
}

// 📥 the categories, each with how many are left for the chosen length and words
const num = (id, low, high, dflt) => Math.min(high, Math.max(low, Math.round(Number($(id).value)) || dflt));
async function loadWikiCategories() {
  const sel = $('wiki-category');
  const keep = sel.value || JSON.parse(sessionStorage.getItem(KEY) || '{}').wikiCategory;
  try {
    const w = await api({ action: 'waiting', max_len: num('wiki-maxlen', 7, 12, 7), words: num('wiki-words', 1, 3, 1) });
    sel.replaceChildren(...w.stats.map((c) => new Option(`${c.category} (${c.left.toLocaleString('he')} נותרו)`, c.category)));
    if (keep && [...sel.options].some((o) => o.value === keep)) sel.value = keep;
  } catch (e) { /* the helper is down: loadCounts says so */ }
}

// What each tool would work on
async function loadCounts() {
  try {
    const c = await api({ action: 'tools' });
    $('hints-pending').textContent = `${c.hints_pending.toLocaleString('he')} מתוך ${c.pairs.toLocaleString('he')} זוגות עדיין בלי רמזים`;
    $('review-current').textContent = `${c.suggestions.toLocaleString('he')} הצעות ממתינות כעת בעורך`;
    wikidataChecks(c.wikidata);
    $('stats').textContent = '';
  } catch (e) {
    $('stats').textContent = `⚠️ ${e.message} (העוזר המקומי פועל? helper/startHint.sh)`;
  }
}

function summary(p) {
  const m = p.summary.replace(/^result: /, '');
  let w;
  if (p.tool === 'hints' && (w = m.match(/written (\d+), failed (\d+), cost \$([\d.]+)/)))
    return `נכתבו ${w[1]}, נכשלו ${w[2]} · $${w[3]}`;
  if (p.tool === 'review' && (w = m.match(/suggestions (\d+)/))) return `${w[1]} הצעות כתיב (ב־📚: מצב → הצעות כתיב)`;
  if (p.tool === 'wikidata' && (w = m.match(/candidates (\d+), new (\d+)/))) return `${Number(w[1]).toLocaleString('he')} מועמדים (${Number(w[2]).toLocaleString('he')} מהקטגוריות שהורדו) · בדף 🧭`;
  if (p.tool === 'wikipedia' && (w = m.match(/suggested (\d+), rejected (\d+)(?:, cost \$([\d.]+))?/)))
    return `${w[1]} הצעות, ${w[2]} נדחו על ידי Claude${w[3] ? ` · $${w[3]}` : ''} (ממתינות ב־📚 ← 📥)`;
  return '';
}

function show(p) {
  if (p.lines.length) {
    $('output').hidden = false;
    $('log').textContent += ($('log').textContent ? '\n' : '') + p.lines.join('\n');
    $('log').scrollTop = $('log').scrollHeight;
  }
  seen = p.total;
  status = p.status;
  const running = p.status === 'running';
  document.querySelectorAll('.tool button.run').forEach((b) => {
    const mine = running && b.dataset.tool === p.tool;
    b.textContent = mine ? '⏹ עצירה' : '▶ הרץ';
    b.classList.toggle('primary', !mine);
    b.disabled = running && !mine;
  });
  document.querySelectorAll('.tool input, .tool select').forEach((x) => { x.disabled = running; });
  $('output-title').textContent = p.tool ? `${NAMES[p.tool] || p.tool} · ${p.started}` : '';
  const s = $('summary');
  const text = summary(p);
  s.className = 'hint';
  if (running) s.textContent = `⏳ ${NAMES[p.tool] || ''} רץ… (אפשר לעזוב את הדף ולחזור)`;
  else if (p.status === 'done') { s.textContent = `✔ הסתיים${text ? `: ${text}` : ''}`; s.className = 'hint ok'; }
  else if (p.status === 'stopped') s.textContent = '⏹ נעצר; מה שנכתב עד אז נשמר';
  else if (p.status === 'error') { s.textContent = '⚠️ ההרצה נכשלה: ראו את הפלט'; s.className = 'hint error'; }
  else s.textContent = '';
}

async function poll() {
  clearTimeout(timer);
  try {
    const before = status;
    const p = await api({ action: 'progress', since: seen });
    show(p);
    if (p.status === 'running') timer = setTimeout(poll, 2000);
    else if (before === 'running') { loadCounts(); if (p.tool === 'wikipedia') loadWikiCategories(); }
  } catch (e) {
    timer = setTimeout(poll, 5000);
  }
}

async function runOrStop(tool) {
  try {
    if (status === 'running') { await api({ action: 'stop' }); return; }
    let body = { action: 'run', tool };
    if (tool === 'hints') {
      const count = Math.min(10000, Math.max(1, Math.round(Number($('hints-count').value)) || 50));
      body = { ...body, count, model: $('hints-model').value, random: $('hints-random').checked, redo: $('hints-redo').checked };
      const st = JSON.parse(sessionStorage.getItem(KEY) || '{}');
      sessionStorage.setItem(KEY, JSON.stringify({ ...st, count, model: body.model, random: body.random, redo: body.redo }));
    }
    if (tool === 'wikipedia') {
      body = { ...body, category: $('wiki-category').value, count: num('wiki-count', 1, 200, 50),
        max_len: num('wiki-maxlen', 7, 12, 7), words: num('wiki-words', 1, 3, 1) };
      const st = JSON.parse(sessionStorage.getItem(KEY) || '{}');
      sessionStorage.setItem(KEY, JSON.stringify({ ...st, wikiCategory: body.category, wikiCount: body.count,
        wikiMaxLen: body.max_len, wikiWords: body.words }));
    }
    if (tool === 'wikidata') {
      body.only = [...$('wikidata-categories').querySelectorAll('input:checked')].map((x) => x.value);
    }
    $('log').textContent = '';
    seen = 0;
    show(await api(body));
    timer = setTimeout(poll, 1500);
  } catch (e) {
    $('summary').textContent = e.message;
    $('summary').className = 'hint error';
  }
}

function setup() {
  try {
    const st = JSON.parse(sessionStorage.getItem(KEY) || '{}');
    if (st.count) $('hints-count').value = st.count;
    if (st.model) $('hints-model').value = st.model;
    $('hints-random').checked = !!st.random;
    $('hints-redo').checked = !!st.redo;
    if (st.wikiCount) $('wiki-count').value = st.wikiCount;
    if (st.wikiMaxLen) $('wiki-maxlen').value = st.wikiMaxLen;
    if (st.wikiWords) $('wiki-words').value = st.wikiWords;
  } catch { /* defaults */ }
  document.querySelectorAll('.tool').forEach((f) => f.addEventListener('submit', (e) => {
    e.preventDefault();
    runOrStop(f.dataset.tool);
  }));
  $('log-close').addEventListener('click', () => { $('output').hidden = true; });
  $('wikidata-all').addEventListener('change', () => {
    if ($('wikidata-all').checked) $('wikidata-categories').querySelectorAll('input').forEach((x) => { x.checked = false; });
    else $('wikidata-all').checked = true;   // ticked by choosing categories; unticking alone means nothing
  });
  ['wiki-maxlen', 'wiki-words'].forEach((id) => $(id).addEventListener('change', loadWikiCategories));
  loadCounts();
  loadWikiCategories();
  // A run already going (or the last one): pick it up
  api({ action: 'progress', since: 0 }).then((p) => {
    if (p.status === 'idle') return;
    show(p);
    if (p.status === 'running') timer = setTimeout(poll, 2000);
  }).catch(() => {});
}

setup();
