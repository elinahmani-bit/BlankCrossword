// Wikidata candidates: hand-pick items into the collection, best known first.
// ✔ adds the word with the clue as shown (source 'wikidata'); ✖ rejects it for
// good (data/wikidata-rejected.tsv), undone from the "rejected" view. Accepted
// items move to the "added" view: ✔ there adds another clue, ↩ returns the
// pair. A word the collection already has (another meaning: קוק, ההר) shows
// its pairs under the description; see wikidata.candidates. Through
// the local helper (hint-server.py, POST /collection); see generator/wikidata.py.
'use strict';

const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const PAGE = 100;
const FINALS = { 'ם': 'מ', 'ן': 'נ', 'ץ': 'צ', 'ף': 'פ', 'ך': 'כ' };
const gridForm = (s) => s.replace(/[^א-ת]/g, '').replace(/[םןץףך]/g, (c) => FINALS[c]);

const $ = (id) => document.getElementById(id);
let all = [];        // every candidate: { word, answer, category, description, sitelinks, freq, fame,
                     //   status: 'open' | 'added' | 'rejected', pairs: [{answer, clue, source, own}] }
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
  restoreState();
}

// The page's state (filters, view, how much is shown, the current row and
// the scroll) is kept for the tab, so going to 📚 and back finds it as it was
const STATE_KEY = 'candidates-state';

function saveState() {
  const c = list[current];
  try {
    sessionStorage.setItem(STATE_KEY, JSON.stringify({
      category: $('category').value, view: $('view').value, q: $('q').value, minFame: $('min-fame').value,
      shown, current: c ? [c.word, c.category] : null, scroll: window.scrollY,
    }));
  } catch { /* storage unavailable: start fresh next time */ }
}

function restoreState() {
  let st = null;
  try { st = JSON.parse(sessionStorage.getItem(STATE_KEY)); } catch { /* ignore */ }
  if (!st) { render(); return; }
  $('view').value = st.view || 'open';
  fillCategories();
  if ([...$('category').options].some((o) => o.value === st.category)) $('category').value = st.category;
  $('q').value = st.q || '';
  $('min-fame').value = st.minFame || '0';
  $('min-fame-value').textContent = $('min-fame').value;
  list = filtered();
  const at = st.current ? list.findIndex((c) => c.word === st.current[0] && c.category === st.current[1]) : -1;
  current = Math.max(0, at);
  shown = Math.max(PAGE, st.shown || PAGE, Math.ceil((current + 1) / PAGE) * PAGE);
  render(true);
  window.scrollTo(0, st.scroll || 0);
}

const SOURCE_NAMES = { puzzle: 'תשבץ', wikipedia: 'ויקיפדיה', manual: 'ידני', wikidata: 'ויקינתונים' };

// The category menu, with how many items each has in the view shown
function fillCategories() {
  const select = $('category');
  const chosen = select.value;
  const view = $('view').value;
  const count = {};
  for (const c of all) if (c.status === view) count[c.category] = (count[c.category] || 0) + 1;
  const names = [...new Set(all.map((c) => c.category))].sort((a, b) => (count[b] || 0) - (count[a] || 0));
  select.replaceChildren(new Option(`הכול (${Object.values(count).reduce((a, b) => a + b, 0)})`, ''),
    ...names.map((n) => new Option(`${n} (${count[n] || 0})`, n)));
  select.value = chosen;
  const n = (status) => all.filter((c) => c.status === status).length;
  $('stats').textContent = `${n('open')} לבחירה · ${n('added')} נוספו · ${n('rejected')} נדחו`;
}

function filtered() {
  const category = $('category').value;
  const min = Number($('min-fame').value);
  const q = $('q').value.trim();
  const view = $('view').value;
  return all.filter((c) => c.status === view && (!category || c.category === category)
    && c.fame >= min && (!q || c.word.includes(q) || c.description.includes(q) || gridForm(c.word).includes(gridForm(q))
      || gridForm(c.answer).includes(gridForm(q)) || c.pairs.some((p) => p.clue.includes(q))));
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
  const clueCell = td('clue', input);
  // The collection's pairs for the word; the ones accepted for this item with ↩
  if (c.pairs.length) {
    const pairs = document.createElement('ul');
    pairs.className = 'pairs';
    for (const p of c.pairs) {
      const li = document.createElement('li');
      const tag = document.createElement('span');
      tag.className = `tag ${p.source}`;
      tag.textContent = SOURCE_NAMES[p.source] || p.source;
      li.append('באוסף: ', Object.assign(document.createElement('b'), { textContent: p.answer }), ` — ${p.clue} `, tag);
      if (p.own) {
        const back = document.createElement('button');
        back.type = 'button';
        back.className = 'return';
        back.textContent = '↩';
        back.title = 'להוציא את הצמד מהאוסף ולהחזיר את הפריט לבחירה';
        back.addEventListener('click', () => returnPair(c, p));
        li.append(back);
      }
      pairs.append(li);
    }
    clueCell.append(pairs);
  }
  td('category', c.category);
  if (c.status === 'rejected') { word.readOnly = true; input.readOnly = true; }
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
  if (c.status === 'rejected') button('↩', 'להחזיר לרשימת הבחירה', () => restore(i));
  else if (c.status === 'added') button('✔', 'להוסיף לאוסף גם את ההגדרה הזו (Enter)', () => decide(i, true));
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

// ✔ (add to the collection) or ✖ (reject); in the "open" view the row leaves
// the list and the next one becomes current; in the "added" view it stays,
// with the new pair
async function decide(i, add) {
  const c = list[i];
  if (!c) return;
  const clue = (clues.get(c.word) ?? c.description).trim();
  const answer = (answers.get(c.word) ?? c.answer).trim();
  try {
    if (add) {
      const { row } = await api({ action: 'accept', word: c.word, answer, clue, category: c.category });
      c.status = 'added';
      c.pairs.push({ answer: row.answer, clue: row.clue, source: row.source, own: true });
      clues.delete(c.word);
      setStatus(`נוסף לאוסף: ${row.answer} — ${row.clue}`, 'ok');
    } else {
      await api({ action: 'reject', answer: c.word, category: c.category });
      c.status = 'rejected';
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
  c.status = 'open';
  setStatus(`הוחזר לבחירה: ${c.word}`, 'ok');
  current = i;
  fillCategories();
  render(true);
  highlight();
}

// ↩ on a pair accepted for the item: out of the collection (not rejected).
// The list is reloaded, since the pair may show under other items too; with
// none of its own left the item is back in the "open" view.
async function returnPair(c, p) {
  try {
    await api({ action: 'return', answer: p.answer, clue: p.clue });
    all = (await api({ action: 'candidates' })).candidates;
  } catch (e) {
    setStatus(e.message, 'error');
    return;
  }
  const back = all.find((x) => x.word === c.word && x.category === c.category)?.status === 'open';
  setStatus(`הוצא מהאוסף: ${p.answer} — ${p.clue}${back ? ' (הפריט חזר לבחירה)' : ''}`, 'ok');
  fillCategories();
  render(true);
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
    const addedView = $('view').value === 'added';
    if (e.key === 'ArrowDown') move(current + 1);
    else if (e.key === 'ArrowUp') move(current - 1);
    else if (e.key === 'Home') move(0);
    else if (e.key === 'End') move(list.length - 1);
    else if (rejectedView && (e.key === 'Enter' || e.key === '+')) { e.preventDefault(); restore(current); }
    else if (rejectedView) return;
    else if (e.key === 'Enter' || e.key === '+') { e.preventDefault(); decide(current, true); }
    else if (!addedView && (e.key === 'Delete' || e.key === '-')) { e.preventDefault(); decide(current, false); }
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
  $('view').addEventListener('change', () => { fillCategories(); refilter(); });
  $('q').addEventListener('input', refilter);
  $('min-fame').addEventListener('input', () => { $('min-fame-value').textContent = $('min-fame').value; refilter(); });
  // A menu or the slider keeps the focus after a change; give the keys back to the list
  for (const id of ['category', 'view', 'min-fame']) $(id).addEventListener('change', () => $(id).blur());
  $('more').addEventListener('click', () => { shown += PAGE; render(true); });
  window.addEventListener('pagehide', saveState);
  setupKeys();
  load();
}

setup();
