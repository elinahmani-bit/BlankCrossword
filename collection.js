// Collection editor: view, search, add, edit and delete the answer/clue pairs
// of data/collection.tsv, through the local helper (hint-server.py, POST /collection).
// Works when opened from the helper (http://127.0.0.1:8765/collection.html).
'use strict';

// Same origin when served by the helper (any port, e.g. a test helper); else the usual helper
const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const PAGE = 300;
const FINALS = { 'ם': 'מ', 'ן': 'נ', 'ץ': 'צ', 'ף': 'פ', 'ך': 'כ' };
const FINAL_OF = { 'מ': 'ם', 'נ': 'ן', 'צ': 'ץ', 'פ': 'ף', 'כ': 'ך' };
const SOURCE_NAMES = { puzzle: 'תשבץ', wikipedia: 'ויקיפדיה', edited: 'נערך', manual: 'ידני' };

const $ = (id) => document.getElementById(id);
let rows = [];
let unwanted = new Set();
let blocked = new Set();
let shown = PAGE;
let editing = null; // the row being edited

const regular = (s) => s.replace(/[םןץףך]/g, (c) => FINALS[c]);
const withFinal = (w) => (w ? w.slice(0, -1) + (FINAL_OF[w.slice(-1)] || w.slice(-1)) : w);
const offState = (answer) => (blocked.has(answer) ? 'blocked' : unwanted.has(answer) ? 'unwanted' : '');

async function api(body) {
  const res = await fetch(API, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `שגיאה ${res.status}`);
  return data;
}

function setStatus(text, kind = '') {
  const el = $('status');
  el.textContent = text;
  el.className = kind;
}

async function load() {
  try {
    const data = await api({ action: 'list' });
    rows = data.rows;
    unwanted = new Set(data.unwanted);
    blocked = new Set(data.blocked);
    render();
  } catch (e) {
    $('stats').textContent = '';
    setStatus(`לא ניתן לטעון את האוסף: ${e.message}. ` +
      'ודאו שהעוזר המקומי פועל (./startHint.sh) ופתחו את הדף בכתובת http://127.0.0.1:8765/collection.html', 'error');
  }
}

function filtered() {
  const q = $('q').value.trim();
  const qAnswer = regular(q.replace(/\s/g, ''));
  const pattern = regular($('pattern').value.replace(/\s/g, ''));
  const patternRe = pattern ? new RegExp('^' + pattern.replace(/[^א-ת]/g, '.') + '$') : null;
  const len = Number($('len').value) || 0;
  const source = $('source').value;
  const state = $('state').value;
  const list = rows.filter((r) => {
    if (q && !r.clue.includes(q) && !(qAnswer && r.answer.includes(qAnswer))) return false;
    if (patternRe && !patternRe.test(r.answer)) return false;
    if (len && r.answer.length !== len) return false;
    if (source && r.source !== source) return false;
    if (state === 'in' && offState(r.answer)) return false;
    if (state === 'off' && !offState(r.answer)) return false;
    return true;
  });
  const sort = $('sort').value;
  const byAnswer = (a, b) => a.answer.localeCompare(b.answer, 'he') || a.clue.localeCompare(b.clue, 'he');
  if (sort === 'length') list.sort((a, b) => a.answer.length - b.answer.length || byAnswer(a, b));
  else if (sort === 'source') list.sort((a, b) => a.source.localeCompare(b.source) || byAnswer(a, b));
  else list.sort(byAnswer);
  return list;
}

function renderStats() {
  const answers = new Set(rows.map((r) => r.answer));
  const inUse = [...answers].filter((a) => !offState(a)).length;
  const bySource = {};
  rows.forEach((r) => { bySource[r.source] = (bySource[r.source] || 0) + 1; });
  const parts = Object.entries(bySource).map(([s, n]) => `${SOURCE_NAMES[s] || s} ${n}`);
  $('stats').textContent = `${answers.size} תשובות (${inUse} בשימוש) · ${rows.length} הגדרות · ${parts.join(' · ')}`;
}

function button(text, title, onClick) {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = text;
  b.title = title;
  b.addEventListener('click', onClick);
  return b;
}

function cell(tr, className, content) {
  const td = document.createElement('td');
  td.className = className;
  if (content instanceof Node) td.append(content);
  else td.textContent = content;
  tr.append(td);
  return td;
}

function rowView(r) {
  const tr = document.createElement('tr');
  const off = offState(r.answer);
  if (off) tr.className = 'excluded';
  if (editing === r) return rowEditor(r, tr);
  cell(tr, 'answer', withFinal(r.answer));
  cell(tr, 'len', String(r.answer.length));
  cell(tr, 'clue', r.clue);
  const tags = document.createElement('span');
  const tag = document.createElement('span');
  tag.className = `tag ${r.source}`;
  tag.textContent = SOURCE_NAMES[r.source] || r.source;
  tags.append(tag);
  if (off) {
    const t = document.createElement('span');
    t.className = 'tag off';
    t.textContent = off === 'blocked' ? 'חסום' : 'לא בשימוש';
    tags.append(t);
  }
  cell(tr, 'source', tags);
  cell(tr, 'where', r.where);
  const actions = cell(tr, 'actions', '');
  actions.append(button('✏️', 'עריכה', () => { editing = r; render(); }));
  actions.append(deleteButton(r));
  if (off === 'unwanted') actions.append(button('✅', 'להשתמש שוב בתשובה', () => setUnwanted(r.answer, false)));
  else if (!off) actions.append(button('🚫', 'לא להשתמש בתשובה בתשבצים חדשים (כל ההגדרות שלה)', () => setUnwanted(r.answer, true)));
  return tr;
}

function deleteButton(r) {
  const b = button('🗑', 'מחיקת ההגדרה (לחיצה שנייה מאשרת)', async () => {
    if (!b.classList.contains('danger')) {
      b.classList.add('danger');
      b.textContent = 'למחוק?';
      setTimeout(() => { b.classList.remove('danger'); b.textContent = '🗑'; }, 4000);
      return;
    }
    try {
      const { left } = await api({ action: 'delete', answer: r.answer, clue: r.clue });
      rows = rows.filter((x) => x !== r);
      render();
      setStatus(`נמחק: ${withFinal(r.answer)} — ${r.clue}` +
        (left ? '' : `. לתשובה ${withFinal(r.answer)} לא נשארו הגדרות, ולכן היא לא תופיע בתשבצים.`), 'ok');
    } catch (e) {
      setStatus(e.message, 'error');
    }
  });
  return b;
}

function rowEditor(r, tr) {
  const answer = document.createElement('input');
  answer.className = 'edit-answer';
  answer.value = withFinal(r.answer);
  const clue = document.createElement('input');
  clue.className = 'edit-clue';
  clue.value = r.clue;
  const save = async () => {
    try {
      const { row } = await api({ action: 'edit', answer: r.answer, clue: r.clue,
        new_answer: answer.value, new_clue: clue.value });
      Object.assign(r, row);
      editing = null;
      render();
      setStatus(`נשמר: ${withFinal(r.answer)} — ${r.clue}`, 'ok');
    } catch (e) {
      setStatus(e.message, 'error');
    }
  };
  const cancel = () => { editing = null; render(); setStatus(''); };
  [answer, clue].forEach((input) => input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') save();
    if (e.key === 'Escape') cancel();
  }));
  cell(tr, 'answer', answer);
  cell(tr, 'len', String(r.answer.length));
  cell(tr, 'clue', clue);
  cell(tr, 'source', SOURCE_NAMES[r.source] || r.source);
  cell(tr, 'where', r.where);
  const actions = cell(tr, 'actions', '');
  actions.append(button('💾', 'שמירה (Enter)', save), button('✖', 'ביטול (Esc)', cancel));
  setTimeout(() => clue.focus(), 0);
  return tr;
}

async function setUnwanted(answer, on) {
  try {
    await api({ action: 'unwanted', answer, on });
    if (on) unwanted.add(answer); else unwanted.delete(answer);
    render();
    setStatus(on ? `${withFinal(answer)} לא תופיע בתשבצים חדשים (נוספה ל-tools/unwanted-words)`
      : `${withFinal(answer)} חזרה לשימוש`, 'ok');
  } catch (e) {
    setStatus(e.message, 'error');
  }
}

function render() {
  renderStats();
  const list = filtered();
  const body = $('rows');
  body.replaceChildren(...list.slice(0, shown).map(rowView));
  $('more').hidden = list.length <= shown;
  $('more').textContent = `הצג עוד (${list.length - shown} נוספות)`;
  if (!$('status').textContent || $('status').className === 'info') {
    setStatus(`${list.length} תוצאות` + (list.length > shown ? `, מוצגות ${shown}` : ''), 'info');
  }
}

function setup() {
  // The column titles stay visible under the page header while scrolling
  const fitHeader = () => document.documentElement.style.setProperty(
    '--header-h', `${document.querySelector('header').offsetHeight}px`);
  fitHeader();
  window.addEventListener('resize', fitHeader);
  for (let n = 2; n <= 12; n++) $('len').append(new Option(String(n), String(n)));
  ['q', 'pattern'].forEach((id) => $(id).addEventListener('input', () => { shown = PAGE; setStatus(''); render(); }));
  ['len', 'source', 'state', 'sort'].forEach((id) => $(id).addEventListener('change', () => { shown = PAGE; setStatus(''); render(); }));
  $('more').addEventListener('click', () => { shown += PAGE; render(); });
  $('add-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      const { row } = await api({ action: 'add', answer: $('new-answer').value, clue: $('new-clue').value });
      rows.push(row);
      $('new-answer').value = '';
      $('new-clue').value = '';
      $('q').value = withFinal(row.answer);   // show the new pair
      render();
      setStatus(`נוסף: ${withFinal(row.answer)} — ${row.clue}`, 'ok');
      $('new-answer').focus();
    } catch (err) {
      setStatus(err.message, 'error');
    }
  });
  load();
}

setup();
