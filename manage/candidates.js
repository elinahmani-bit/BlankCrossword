// 🧭 Candidates: hand-pick items into the collection, best known first, from
// two sources. Wikidata items (tools/wikidata-download.py; the clue is their
// description) and Wikipedia ones (tools/add-wikipedia.py --preview; the clue
// is Claude's, the article's definition under it). ✔ adds the word with the
// clue as shown; ✖ rejects it (not offered again), undone from the "rejected"
// view, which also has the items Claude rejected. Added items move to the
// "added" view: ✔ there adds another clue, ↩ returns the pair. A word the
// collection already has (another meaning: קוק, ההר) shows its pairs under the
// clue. Through the local helper (helper/hint-server.py, POST /collection); see
// helper/generator/wikidata.py and wikipedia.py (review_items).
'use strict';

const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const PAGE = 100;
const FINALS = { 'ם': 'מ', 'ן': 'נ', 'ץ': 'צ', 'ף': 'פ', 'ך': 'כ' };
const gridForm = (s) => s.replace(/[^א-ת]/g, '').replace(/[םןץףך]/g, (c) => FINALS[c]);

const $ = (id) => document.getElementById(id);
let all = [];        // every candidate: { source: 'wikidata' | 'wikipedia', id, word, answer, category, description,
                     //   definition, reason, sitelinks, freq, fame, status: 'open' | 'added' | 'rejected',
                     //   pairs: [{answer, clue, source, own}], key (Wikipedia: the waiting item), date }
let newSince = '';   // the last Wikipedia run's start: its items are "חדש"
let list = [];       // the ones shown, in order
let shown = PAGE;
let current = 0;     // index in list of the highlighted row
const clues = new Map();   // id → the clue as edited (kept while the page is open)
const answers = new Map(); // id → the answer as edited (נחל שורק → שורק, הנגב → נגב)
const isNew = (c) => c.source === 'wikipedia' && c.status === 'open' && newSince && c.date >= newSince;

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

async function fetchAll() {
  const data = await api({ action: 'candidates' });
  all = data.candidates;
  newSince = data.new_since || '';
}

async function load() {
  try {
    await fetchAll();
  } catch (e) {
    $('stats').textContent = '';
    setStatus(`לא ניתן לטעון: ${e.message}. ודאו שהעוזר המקומי פועל (helper/startHint.sh)`, 'error');
    return;
  }
  if (!all.length) {
    setStatus('אין מועמדים: הריצו את ההורדה מוויקינתונים או ערכים מוויקיפדיה (🛠 כלים)', 'error');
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
      source: $('source').value, len: $('len').value, category: $('category').value, view: $('view').value, q: $('q').value, minFame: $('min-fame').value,
      shown, current: c ? c.id : null, scroll: window.scrollY,
    }));
  } catch { /* storage unavailable: start fresh next time */ }
}

function restoreState() {
  let st = null;
  try { st = JSON.parse(sessionStorage.getItem(STATE_KEY)); } catch { /* ignore */ }
  // candidates.html#wikipedia (from 🛠 Tools, after a run): the Wikipedia items to review, new first
  if (location.hash === '#wikipedia') {
    history.replaceState(null, '', location.pathname);
    st = { source: 'wikipedia', view: 'open' };
  }
  if (!st) { render(); return; }
  $('source').value = st.source || '';
  $('view').value = st.view || 'open';
  fillCategories();
  if ([...$('len').options].some((o) => o.value === st.len)) $('len').value = st.len;
  if ([...$('category').options].some((o) => o.value === st.category)) $('category').value = st.category;
  $('q').value = st.q || '';
  $('min-fame').value = st.minFame || '0';
  $('min-fame-value').textContent = $('min-fame').value;
  list = filtered();
  const at = typeof st.current === 'string' ? list.findIndex((c) => c.id === st.current) : -1;
  current = Math.max(0, at);
  shown = Math.max(PAGE, st.shown || PAGE, Math.ceil((current + 1) / PAGE) * PAGE);
  render(true);
  window.scrollTo(0, st.scroll || 0);
}

const SOURCE_NAMES = { puzzle: 'תשבץ', wikipedia: 'ויקיפדיה', manual: 'ידני', wikidata: 'ויקינתונים' };

// The source and category menus, with how many items each has in the view shown
function fillCategories() {
  const view = $('view').value;
  const source = $('source').value;
  const sourceCount = {};
  for (const c of all) if (c.status === view) sourceCount[c.source] = (sourceCount[c.source] || 0) + 1;
  for (const o of $('source').options) {
    const n = o.value ? sourceCount[o.value] || 0 : Object.values(sourceCount).reduce((a, b) => a + b, 0);
    o.textContent = `${o.dataset.name || (o.dataset.name = o.textContent)} (${n})`;
  }
  const select = $('category');
  const chosen = select.value;
  const mine = all.filter((c) => !source || c.source === source);
  const count = {};
  for (const c of mine) if (c.status === view && c.category) count[c.category] = (count[c.category] || 0) + 1;
  const names = [...new Set(mine.map((c) => c.category).filter(Boolean))].sort((a, b) => (count[b] || 0) - (count[a] || 0));
  select.replaceChildren(new Option(`הכול (${Object.values(count).reduce((a, b) => a + b, 0)})`, ''),
    ...names.map((n) => new Option(`${n} (${count[n] || 0})`, n)));
  select.value = names.includes(chosen) ? chosen : '';
  // Lengths: of the answer as in the grid, for the source and category chosen
  const lenSelect = $('len');
  const lenChosen = lenSelect.value;
  const lenCount = {};
  for (const c of mine) {
    if (c.status === view && (!select.value || c.category === select.value)) lenCount[answerLength(c)] = (lenCount[answerLength(c)] || 0) + 1;
  }
  const lens = Object.keys(lenCount).map(Number).sort((a, b) => a - b);
  lenSelect.replaceChildren(new Option(`הכול (${Object.values(lenCount).reduce((a, b) => a + b, 0)})`, ''),
    ...lens.map((n) => new Option(`${n} (${lenCount[n]})`, String(n))));
  if (lenChosen && !lens.includes(Number(lenChosen))) lenSelect.append(new Option(`${lenChosen} (0)`, lenChosen));
  lenSelect.value = lenChosen;
  const n = (status) => mine.filter((c) => c.status === status).length;
  $('stats').textContent = `${n('open')} לבחירה · ${n('added')} נוספו · ${n('rejected')} נדחו`;
}

const answerLength = (c) => gridForm(c.answer).length;

function filtered() {
  const source = $('source').value;
  const len = Number($('len').value) || 0;
  const category = $('category').value;
  const min = Number($('min-fame').value);
  const q = $('q').value.trim();
  const view = $('view').value;
  const out = all.filter((c) => c.status === view && (!source || c.source === source) && (!category || c.category === category)
    && (!len || answerLength(c) === len) && c.fame >= min && (!q || c.word.includes(q) || c.description.includes(q) || c.definition.includes(q)
      || gridForm(c.word).includes(gridForm(q)) || gridForm(c.answer).includes(gridForm(q)) || c.pairs.some((p) => p.clue.includes(q))));
  // The last Wikipedia run's items first (the rest stays best known first)
  return view === 'open' ? [...out.filter(isNew), ...out.filter((c) => !isNew(c))] : out;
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
  word.value = answers.get(c.id) ?? c.answer;
  word.title = 'התשובה (אפשר לערוך: N)';
  const wordCell = td('word', word);
  const link = document.createElement('a');
  link.href = c.article || `https://he.wikipedia.org/w/index.php?search=${encodeURIComponent(c.word)}`;
  link.target = '_blank';
  link.rel = 'noopener';
  link.title = c.article ? `הפסקה הראשונה של הערך "${c.word}" (W); Ctrl+לחיצה: הערך המלא` : `חיפוש "${c.word}" בוויקיפדיה`;
  link.textContent = '🔗';
  // A click opens the summary under the row; Ctrl/middle click, the page
  link.addEventListener('click', (e) => {
    if (!c.article || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    current = i;
    highlight(false);
    toggleSummary();
  });
  wordCell.append(link);
  // The full Wikidata name, when the answer offered is shorter (a person's surname)
  if (c.source === 'wikidata' && gridForm(c.word) !== gridForm(c.answer)) {
    const full = document.createElement('div');
    full.className = 'full-name';
    full.textContent = c.word;
    wordCell.append(full);
  }
  // A generic item (חסידה): ranked before its variants (חסידה לבנה…)
  if (c.variants) {
    const note = document.createElement('div');
    note.className = 'full-name';
    note.textContent = `כללי ל-${c.variants} ברשימה`;
    note.title = 'שם כללי: מדורג לפני הפריטים שמתחילים בו (חסידה לפני חסידה לבנה)';
    wordCell.append(note);
  }
  const len = td('len', String(gridForm(word.value).length));
  editKeys(word, i);
  word.addEventListener('input', () => {
    answers.set(c.id, word.value);
    len.textContent = String(gridForm(word.value).length);
  });
  const input = document.createElement('input');
  input.value = clues.get(c.id) ?? c.description;
  if (c.source === 'wikipedia' && !c.description) input.placeholder = c.status === 'added' ? 'הגדרה נוספת לערך' : 'כתבו הגדרה (Claude לא הציע)';
  input.addEventListener('input', () => clues.set(c.id, input.value));
  editKeys(input, i);
  const clueCell = td('clue', input);
  // A Wikipedia item: the article's definition (what Claude worked from); a rejected one: why
  if (c.source === 'wikipedia' && (c.definition || c.reason)) {
    const def = document.createElement('div');
    def.className = 'definition';
    def.textContent = c.status === 'rejected' && c.reason ? `${c.reason}${c.definition ? ` · ${c.definition}` : ''}` : c.definition;
    clueCell.append(def);
  }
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
  const catCell = td('category', c.category);
  const from = document.createElement('span');
  from.className = `tag ${c.source}`;
  from.textContent = SOURCE_NAMES[c.source];
  catCell.append(from);
  if (isNew(c)) {
    const fresh = document.createElement('span');
    fresh.className = 'tag new';
    fresh.textContent = 'חדש';
    fresh.title = 'מההרצה האחרונה של ערכים מוויקיפדיה';
    catCell.append(fresh);
  }
  if (c.status === 'rejected') { word.readOnly = true; input.readOnly = true; }
  const fame = document.createElement('span');
  const bar = document.createElement('span');
  bar.className = 'bar';
  bar.style.width = `${Math.round(c.fame * 6)}px`;
  fame.append(bar, String(c.fame));
  td('fame', fame).title = `ויקיפדיה ב-${c.sitelinks} שפות` + (c.source === 'wikidata' ? ` · ${c.freq ? `${c.freq} הופעות בכתוביות` : 'לא בכתוביות'}` : '')
    + (c.variants ? ` · מעל ${c.variants} פריטים שמתחילים בשמו` : '');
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
  if (!tr) { hideSummary(); return; }
  tr.classList.add('current');
  if (scroll) tr.scrollIntoView({ block: 'nearest' });
  if (!$('summary').hidden) showSummary();   // follows the current row while open
}

// ----- The article's first paragraph, under the current row -----
// From Wikipedia's summary service (fetched by the browser, as opening the
// page would be). Select a few words and "← להגדרה" puts them in the clue.
const summaries = new Map();   // article title → { title, extract } (or { error })

function articleTitle(c) {
  return c.article ? c.article.split('/wiki/')[1] || '' : '';
}

async function fetchSummary(title) {
  if (summaries.has(title)) return summaries.get(title);
  let result;
  try {
    const res = await fetch(`https://he.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(title)}`);
    if (!res.ok) throw new Error(`שגיאה ${res.status}`);
    const data = await res.json();
    result = { title: data.title || title, extract: data.extract || '' };
  } catch (e) {
    result = { error: e.message };
  }
  summaries.set(title, result);
  return result;
}

function toggleSummary() {
  if (!$('summary').hidden && $('summary').dataset.word === list[current]?.id) hideSummary();
  else showSummary();
}

function hideSummary() {
  $('summary').hidden = true;
  delete $('summary').dataset.word;
}

async function showSummary() {
  const c = list[current];
  const tr = $('rows').children[current];
  const box = $('summary');
  if (!c || !tr) { hideSummary(); return; }
  box.hidden = false;
  box.dataset.word = c.id;
  // Under the row, across the answer and clue columns
  const row = tr.getBoundingClientRect();
  const clue = tr.querySelector('td.clue').getBoundingClientRect();
  box.style.top = `${row.bottom + window.scrollY + 4}px`;
  box.style.right = `${document.documentElement.clientWidth - row.right + 40}px`;
  box.style.width = `${Math.max(360, row.right - clue.left - 40)}px`;
  const title = articleTitle(c);
  $('summary-link').href = c.article || `https://he.wikipedia.org/w/index.php?search=${encodeURIComponent(c.word)}`;
  $('summary-title').textContent = c.word;
  if (!title) { $('summary-text').textContent = 'אין ערך בוויקיפדיה העברית'; return; }
  $('summary-text').textContent = 'טוען…';
  const data = await fetchSummary(title);
  if (box.dataset.word !== c.id) return;    // moved on meanwhile
  $('summary-title').textContent = data.title || c.word;
  $('summary-text').textContent = data.error ? `לא ניתן לטעון את התקציר (${data.error})` : (data.extract || 'אין תקציר');
}

// "← להגדרה": the words selected in the summary become the clue
function selectionToClue() {
  const sel = window.getSelection();
  const text = sel && $('summary-text').contains(sel.anchorNode) ? sel.toString().replace(/\s+/g, ' ').trim() : '';
  if (!text) { setStatus('סמנו בתקציר את המילים להגדרה', 'error'); return; }
  const c = list[current];
  const input = $('rows').children[current]?.querySelector('td.clue input');
  if (!c || !input) return;
  input.value = text;
  clues.set(c.id, text);
  input.focus();
  input.setSelectionRange(text.length, text.length);
  const answer = gridForm(answers.get(c.id) ?? c.answer);
  if (answer.length >= 2 && gridForm(text).includes(answer)) setStatus('⚠️ ההגדרה מכילה את התשובה: ערכו אותה לפני ההוספה', 'error');
  else setStatus('ההגדרה הוחלפה בטקסט שסומן (Enter להוספה, אפשר לערוך)', 'info');
}

// ✔ (add to the collection) or ✖ (reject); in the "open" view the row leaves
// the list and the next one becomes current; in the "added" view it stays,
// with the new pair
async function decide(i, add) {
  const c = list[i];
  if (!c) return;
  const clue = (clues.get(c.id) ?? c.description).trim();
  const answer = (answers.get(c.id) ?? c.answer).trim();
  const wiki = c.source === 'wikipedia';
  try {
    if (add) {
      const body = !wiki ? { action: 'accept', word: c.word, answer, clue, category: c.category }
        : c.status === 'added' ? { action: 'adopt_more', title: c.word, answer, clue }
          : { action: 'adopt', answer: c.key, clue, new_answer: answer };
      const { row } = await api(body);
      c.status = 'added';
      c.pairs.push({ answer: row.answer, clue: row.clue, source: row.source, own: true });
      clues.delete(c.id);
      setStatus(`נוסף לאוסף: ${row.answer} — ${row.clue}`, 'ok');
    } else {
      await api(wiki ? { action: 'reject_waiting', answer: c.key } : { action: 'reject', answer: c.word, category: c.category });
      c.status = 'rejected';
      if (wiki) c.reason = 'נדחה בסקירה';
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
    await api(c.source === 'wikipedia' ? { action: 'restore_waiting', answer: c.key } : { action: 'unreject', answer: c.word });
  } catch (e) {
    setStatus(e.message, 'error');
    return;
  }
  c.status = 'open';
  if (c.source === 'wikipedia' && c.reason.startsWith('Claude')) setStatus(`הוחזר לבחירה: ${c.word} (Claude לא הציע הגדרה: כתבו אחת)`, 'ok');
  else setStatus(`הוחזר לבחירה: ${c.word}`, 'ok');
  c.reason = '';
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
    await api({ action: p.source === 'wikipedia' ? 'return_wikipedia' : 'return', answer: p.answer, clue: p.clue });
    await fetchAll();
  } catch (e) {
    setStatus(e.message, 'error');
    return;
  }
  const back = all.find((x) => x.id === c.id)?.status === 'open';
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
    if (e.code === 'KeyW') { e.preventDefault(); toggleSummary(); return; }
    if (e.key === 'Escape' && !$('summary').hidden) { e.preventDefault(); hideSummary(); return; }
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
  $('category').addEventListener('change', () => { fillCategories(); refilter(); });
  $('len').addEventListener('change', refilter);
  $('clear').addEventListener('click', () => {
    $('q').value = '';
    $('len').value = '';
    $('source').value = '';
    $('category').value = '';
    $('min-fame').value = '0';
    $('min-fame-value').textContent = '0';
    fillCategories();
    refilter();
    $('q').focus();
  });
  $('legend-btn').addEventListener('click', () => {
    const open = $('legend').hidden;
    $('legend').hidden = !open;
    $('legend-btn').setAttribute('aria-expanded', String(open));
  });
  $('source').addEventListener('change', () => { fillCategories(); refilter(); });
  $('view').addEventListener('change', () => { fillCategories(); refilter(); });
  $('q').addEventListener('input', refilter);
  $('min-fame').addEventListener('input', () => { $('min-fame-value').textContent = $('min-fame').value; refilter(); });
  // A menu or the slider keeps the focus after a change; give the keys back to the list
  for (const id of ['len', 'source', 'category', 'view', 'min-fame']) $(id).addEventListener('change', () => $(id).blur());
  $('more').addEventListener('click', () => { shown += PAGE; render(true); });
  window.addEventListener('pagehide', saveState);
  // The summary: keep the selection when the button is pressed; close on a click elsewhere
  $('summary-use').addEventListener('mousedown', (e) => e.preventDefault());
  $('summary-use').addEventListener('click', selectionToClue);
  $('summary-close').addEventListener('click', hideSummary);
  document.addEventListener('mousedown', (e) => {
    if (!$('summary').hidden && !e.target.closest('#summary, td.word a')) hideSummary();
  });
  window.addEventListener('resize', () => { if (!$('summary').hidden) showSummary(); });
  setupKeys();
  load();
}

setup();
