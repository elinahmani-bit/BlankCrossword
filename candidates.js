// Wikidata candidates: hand-pick items into the collection, best known first.
// ✔ adds the word with the clue as shown (source 'wikidata'); ✖ rejects it for
// good (data/wikidata-rejected.tsv), undone from the "rejected" view. Through
// the local helper (hint-server.py, POST /collection); see generator/wikidata.py.
'use strict';

const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const PAGE = 100;
const FINALS = { 'ם': 'מ', 'ן': 'נ', 'ץ': 'צ', 'ף': 'פ', 'ך': 'כ' };
const gridForm = (s) => s.replace(/[^א-ת]/g, '').replace(/[םןץףך]/g, (c) => FINALS[c]);

const $ = (id) => document.getElementById(id);
let all = [];        // every candidate: { word, category, description, sitelinks, freq, fame, rejected }
let list = [];       // the ones shown, in order
let shown = PAGE;
let current = 0;     // index in list of the highlighted row
const clues = new Map();   // word → the clue as edited (kept while the page is open)
const answers = new Map(); // word → the answer as edited (נחל שורק → שורק)

async function api(body) {
  const res = await fetch(API, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `שגיאה ${res.status}`);
  return data;
}

function setStatus(text, kind = '') {
  $('status').textContent = text;
  $('status').className = kind;
}

async function load() {
  try {
    all = (await api({ action: 'candidates' })).candidates;
  } catch (e) {
    $('stats').textContent = '';
    setStatus(`לא ניתן לטעון: ${e.message}. ודאו שהעוזר המקומי פועל (./startHint.sh) ושהורץ tools/wikidata-download.py`, 'error');
    return;
  }
  if (!all.length) {
    setStatus('אין מועמדים: הריצו python3 tools/wikidata-download.py', 'error');
    return;
  }
  fillCategories();
  render();
}

// The category menu, with how many items are left to decide in each
function fillCategories() {
  const select = $('category');
  const chosen = select.value;
  const open = {};
  for (const c of all) if (!c.rejected) open[c.category] = (open[c.category] || 0) + 1;
  const names = [...new Set(all.map((c) => c.category))].sort((a, b) => (open[b] || 0) - (open[a] || 0));
  select.replaceChildren(new Option(`הכול (${all.filter((c) => !c.rejected).length})`, ''),
    ...names.map((n) => new Option(`${n} (${open[n] || 0})`, n)));
  select.value = chosen;
  $('stats').textContent = `${Object.values(open).reduce((a, b) => a + b, 0)} לבחירה · ${all.filter((c) => c.rejected).length} נדחו`;
}

function filtered() {
  const category = $('category').value;
  const min = Number($('min-fame').value);
  const q = $('q').value.trim();
  const rejected = $('view').value === 'rejected';
  return all.filter((c) => c.rejected === rejected && (!category || c.category === category)
    && c.fame >= min && (!q || c.word.includes(q) || c.description.includes(q) || gridForm(c.word).includes(gridForm(q))
      || gridForm(c.answer).includes(gridForm(q))));
}

function render(keepCurrent = false) {
  list = filtered();
  if (!keepCurrent) { current = 0; shown = PAGE; }
  current = Math.max(0, Math.min(current, list.length - 1));
  const body = $('rows');
  body.replaceChildren(...list.slice(0, shown).map(rowView));
  $('more').hidden = list.length <= shown;
  $('more').textContent = `הצג עוד (${list.length - shown} נוספים)`;
  highlight(false);
  if (!$('status').textContent || $('status').className === 'info') {
    setStatus(list.length ? `${list.length} מועמדים` : 'אין מועמדים בסינון הזה', 'info');
  }
}

function rowView(c, i) {
  const tr = document.createElement('tr');
  const td = (cls, content) => {
    const cell = document.createElement('td');
    cell.className = cls;
    if (content instanceof Node) cell.append(content); else cell.textContent = content;
    tr.append(cell);
    return cell;
  };
  td('rank', String(i + 1));
  // The answer, editable: a name's kind can go (נחל שורק → שורק, for "נחל בישראל")
  const word = document.createElement('input');
  word.className = 'word-input';
  word.value = answers.get(c.word) ?? c.answer;
  word.title = 'התשובה (אפשר לערוך: N)';
  const wordCell = td('word', word);
  const link = document.createElement('a');
  link.href = c.article || `https://he.wikipedia.org/w/index.php?search=${encodeURIComponent(c.word)}`;
  link.target = '_blank';
  link.rel = 'noopener';
  link.title = c.article ? `הערך "${c.word}" בוויקיפדיה` : `חיפוש "${c.word}" בוויקיפדיה`;
  link.textContent = '🔗';
  wordCell.append(link);
  // The full Wikidata name, when the answer offered is shorter (a person's surname)
  if (gridForm(c.word) !== gridForm(c.answer)) {
    const full = document.createElement('div');
    full.className = 'full-name';
    full.textContent = c.word;
    wordCell.append(full);
  }
  const len = td('len', String(gridForm(word.value).length));
  editKeys(word, i);
  word.addEventListener('input', () => {
    answers.set(c.word, word.value);
    len.textContent = String(gridForm(word.value).length);
  });
  const input = document.createElement('input');
  input.value = clues.get(c.word) ?? c.description;
  input.addEventListener('input', () => clues.set(c.word, input.value));
  editKeys(input, i);
  td('clue', input);
  td('category', c.category);
  if (c.rejected) { word.readOnly = true; input.readOnly = true; }
  const fame = document.createElement('span');
  const bar = document.createElement('span');
  bar.className = 'bar';
  bar.style.width = `${Math.round(c.fame * 6)}px`;
  fame.append(bar, String(c.fame));
  td('fame', fame).title = `ויקיפדיה ב-${c.sitelinks} שפות · ${c.freq ? `${c.freq} הופעות בכתוביות` : 'לא בכתוביות'}`;
  const actions = td('actions', '');
  const button = (text, title, fn) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = text;
    b.title = title;
    b.addEventListener('click', fn);
    actions.append(b);
  };
  if (c.rejected) button('↩', 'להחזיר לרשימת הבחירה', () => restore(i));
  else {
    button('✔', 'להוסיף לאוסף עם ההגדרה הזו (Enter)', () => decide(i, true));
    button('✖', 'לא להוסיף, ולא להציג שוב (Delete)', () => decide(i, false));
  }
  tr.addEventListener('click', (e) => {
    if (e.target.closest('button, input, a')) return;
    current = i;
    highlight(false);
  });
  return tr;
}

// In the answer and clue boxes: Enter adds, Esc goes back to the list
function editKeys(input, i) {
  input.addEventListener('focus', () => { current = i; highlight(false); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !input.readOnly) { e.preventDefault(); decide(i, true); }
    if (e.key === 'Escape') { e.preventDefault(); input.blur(); }
    e.stopPropagation();
  });
}

function highlight(scroll = true) {
  const rowsEl = $('rows').children;
  for (const tr of rowsEl) tr.classList.remove('current');
  const tr = rowsEl[current];
  if (!tr) return;
  tr.classList.add('current');
  if (scroll) tr.scrollIntoView({ block: 'nearest' });
}

// ✔ (add to the collection) or ✖ (reject); the row leaves the list and the
// next one becomes current
async function decide(i, add) {
  const c = list[i];
  if (!c) return;
  const clue = (clues.get(c.word) ?? c.description).trim();
  const answer = (answers.get(c.word) ?? c.answer).trim();
  try {
    if (add) {
      const { row } = await api({ action: 'accept', word: c.word, answer, clue, category: c.category });
      all = all.filter((x) => x !== c);
      setStatus(`נוסף לאוסף: ${row.answer} — ${row.clue}`, 'ok');
    } else {
      await api({ action: 'reject', answer: c.word, category: c.category });
      c.rejected = true;
      setStatus(`נדחה: ${c.word}`, 'ok');
    }
  } catch (e) {
    setStatus(e.message, 'error');
    return;
  }
  current = i;
  fillCategories();
  render(true);
  highlight();
}

async function restore(i) {
  const c = list[i];
  try {
    await api({ action: 'unreject', answer: c.word });
  } catch (e) {
    setStatus(e.message, 'error');
    return;
  }
  c.rejected = false;
  setStatus(`הוחזר לבחירה: ${c.word}`, 'ok');
  current = i;
  fillCategories();
  render(true);
  highlight();
}

function setupKeys() {
  document.addEventListener('keydown', (e) => {
    if (e.target.closest('input, select') || e.ctrlKey || e.metaKey || e.altKey || !list.length) return;
    const move = (to) => {
      e.preventDefault();
      current = Math.max(0, Math.min(list.length - 1, to));
      if (current >= shown) { shown = Math.ceil((current + 1) / PAGE) * PAGE; render(true); }
      highlight();
    };
    const rejectedView = $('view').value === 'rejected';
    if (e.key === 'ArrowDown') move(current + 1);
    else if (e.key === 'ArrowUp') move(current - 1);
    else if (e.key === 'Home') move(0);
    else if (e.key === 'End') move(list.length - 1);
    else if (rejectedView && (e.key === 'Enter' || e.key === '+')) { e.preventDefault(); restore(current); }
    else if (rejectedView) return;
    else if (e.key === 'Enter' || e.key === '+') { e.preventDefault(); decide(current, true); }
    else if (e.key === 'Delete' || e.key === '-') { e.preventDefault(); decide(current, false); }
    else if (e.code === 'KeyE' || e.code === 'KeyN') {
      e.preventDefault();
      const input = $('rows').children[current]?.querySelector(e.code === 'KeyE' ? 'td.clue input' : 'td.word input');
      if (input) { input.focus(); input.setSelectionRange(input.value.length, input.value.length); }
    }
  });
}

function setup() {
  const fit = () => {
    const css = document.documentElement.style;
    css.setProperty('--header-h', `${document.querySelector('header').offsetHeight}px`);
    css.setProperty('--controls-h', `${$('controls').offsetHeight}px`);
  };
  new ResizeObserver(fit).observe(document.querySelector('header'));
  new ResizeObserver(fit).observe($('controls'));
  const refilter = () => { setStatus(''); render(); };
  $('category').addEventListener('change', refilter);
  $('view').addEventListener('change', refilter);
  $('q').addEventListener('input', refilter);
  $('min-fame').addEventListener('input', () => { $('min-fame-value').textContent = $('min-fame').value; refilter(); });
  // A menu or the slider keeps the focus after a change; give the keys back to the list
  for (const id of ['category', 'view', 'min-fame']) $(id).addEventListener('change', () => $(id).blur());
  $('more').addEventListener('click', () => { shown += PAGE; render(true); });
  setupKeys();
  load();
}

setup();
