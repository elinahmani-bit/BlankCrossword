// Collection editor: view, search, add, edit and delete the answer/clue pairs
// of data/collection.tsv, through the local helper (hint-server.py, POST /collection).
// Works when opened from the helper (http://127.0.0.1:8765/collection.html).
'use strict';

// Same origin when served by the helper (any port, e.g. a test helper); else the usual helper
const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const PAGE = 300;
const FINALS = { 'ם': 'מ', 'ן': 'נ', 'ץ': 'צ', 'ף': 'פ', 'ך': 'כ' };
const SOURCE_NAMES = { puzzle: 'תשבץ', wikipedia: 'ויקיפדיה', manual: 'ידני', wikidata: 'ויקינתונים' };

const $ = (id) => document.getElementById(id);
let rows = [];
let unwanted = new Set();
let blocked = new Set();
let suggestions = {}; // written answer → { suggestion, reason } (tools/review-answers.py)
let hints = {};       // 'grid answer\tclue' → [nudge, hint] (tools/write-hints.py)
const hintKey = (answer, clue) => `${gridForm(answer)}\t${clue}`;
let shown = PAGE;
let editing = null; // the row being edited

const regular = (s) => s.replace(/[םןץףך]/g, (c) => FINALS[c]);
// Answers are kept as written ("קב ונקי", "ג'מייקה"); the grid form is the
// letters alone, without final forms ("קבונקי"): the word lists, search,
// and lengths use it
const gridForm = (s) => regular(s.replace(/[^א-ת]/g, ''));
const offState = (answer) => {
  const g = gridForm(answer);
  return blocked.has(g) ? 'blocked' : unwanted.has(g) ? 'unwanted' : '';
};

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
    suggestions = data.suggestions || {};
    hints = data.hints || {};
    restoreState();
    if (!waiting) api({ action: 'waiting' }).then((w) => { waiting = waiting || w; renderStats(); }).catch(() => {});
  } catch (e) {
    $('stats').textContent = '';
    setStatus(`לא ניתן לטעון את האוסף: ${e.message}. ` +
      'ודאו שהעוזר המקומי פועל (./startHint.sh) ופתחו את הדף בכתובת http://127.0.0.1:8765/collection.html', 'error');
  }
}

// The two fields filter the list as you type: the answer field by answer (any
// of its comma-separated parts, by letters), the clue field by clue text
function fieldFilter() {
  const parts = $('new-answer').value.split(',').map(gridForm).filter(Boolean);
  return { parts, clue: $('new-clue').value.trim().replace(/\s+/g, ' ') };
}
const answerMatches = (parts, written) => !parts.length || parts.some((p) => gridForm(written).includes(p));

function filtered() {
  const { parts, clue: clueText } = fieldFilter();
  const len = Number($('len').value) || 0;
  const source = $('source').value;
  const state = $('state').value;
  const list = rows.filter((r) => {
    const g = gridForm(r.answer);
    if (clueText && !r.clue.includes(clueText)) return false;
    if (!answerMatches(parts, r.answer)) return false;
    if (len && g.length !== len) return false;
    if (source && r.source !== source) return false;
    if (state === 'in' && offState(r.answer)) return false;
    if (state === 'off' && !offState(r.answer)) return false;
    if (state === 'suggest' && !suggestions[r.answer]) return false;
    if (state === 'hints' && !hints[hintKey(r.answer, r.clue)]) return false;
    if (state === 'nohints' && hints[hintKey(r.answer, r.clue)]) return false;
    return true;
  });
  const sort = $('sort').value;
  const byAnswer = (a, b) => gridForm(a.answer).localeCompare(gridForm(b.answer), 'he')
    || a.answer.localeCompare(b.answer, 'he') || a.clue.localeCompare(b.clue, 'he');
  if (sort === 'length') list.sort((a, b) => gridForm(a.answer).length - gridForm(b.answer).length || byAnswer(a, b));
  else if (sort === 'source') list.sort((a, b) => a.source.localeCompare(b.source) || byAnswer(a, b));
  else list.sort(byAnswer);
  return list;
}

function renderStats() {
  const answers = new Set(rows.map((r) => gridForm(r.answer)));
  const inUse = [...answers].filter((a) => !offState(a)).length;
  const bySource = {};
  rows.forEach((r) => { bySource[r.source] = (bySource[r.source] || 0) + 1; });
  const parts = Object.entries(bySource).map(([s, n]) => `${SOURCE_NAMES[s] || s} ${n}`);
  const open = Object.keys(suggestions).length;
  $('suggest-option').textContent = `הצעות כתיב (${open})`;
  if (waiting) $('waiting-option').textContent = `📥 ממתינים מוויקיפדיה (${waiting.items.filter((x) => x.verdict === 'keep').length})`;
  const withHints = rows.filter((r) => hints[hintKey(r.answer, r.clue)]).length;
  $('hints-option').textContent = `💡 עם רמזים (${withHints})`;
  $('nohints-option').textContent = `בלי רמזים (${rows.length - withHints})`;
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
  tr.title = 'לחיצה כפולה: העתקה לטופס ההוספה';
  tr.addEventListener('dblclick', (e) => {
    if (e.target.closest('button')) return;
    copyToAddForm(r);
  });
  const answerCell = cell(tr, 'answer', r.answer);
  if (suggestions[r.answer]) answerCell.append(suggestionChip(r.answer));
  cell(tr, 'len', String(gridForm(r.answer).length));
  const clueCell = cell(tr, 'clue', r.clue);
  const prepared = hints[hintKey(r.answer, r.clue)];
  if (prepared) {
    const mark = document.createElement('span');
    mark.className = 'hint-mark';
    mark.textContent = ' 💡';
    mark.title = `רמזים מוכנים (לתשבץ שנוצר):\n💡 ${prepared[0]}\n💡💡 ${prepared[1]}\n(עריכה: ✏️)`;
    clueCell.append(mark);
  }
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
  if (r.source === 'wikidata') actions.append(button('↩', 'להחזיר לרשימת המועמדים מוויקינתונים (🧭)', () => returnToCandidates(r)));
  if (off === 'unwanted') actions.append(button('✅', 'להשתמש שוב בתשובה', () => setUnwanted(r.answer, false)));
  else if (!off) actions.append(button('🚫', 'לא להשתמש בתשובה בתשבצים חדשים (כל ההגדרות שלה)', () => setUnwanted(r.answer, true)));
  return tr;
}

// Double click on a row: its clue, and all the answers it has, go to the add
// form, to add more answers to the clue (or the same answers to a new clue)
let copiedFrom = null;   // the row last copied to the add form
let backTo = null;       // the list as it was then: { row, filters, shown, scroll }
const FILTERS = ['new-answer', 'new-clue', 'len', 'source', 'state', 'sort'];

function copyToAddForm(r) {
  copiedFrom = r;
  backTo = { row: r, filters: FILTERS.map((id) => $(id).value), shown, scroll: window.scrollY };
  $('back').hidden = false;
  window.getSelection()?.removeAllRanges();
  const answers = rows.filter((x) => x.clue === r.clue).map((x) => x.answer);
  $('new-answer').value = `${[...new Set(answers)].join(', ')}, `;
  $('new-clue').value = r.clue;
  $('add-form').scrollIntoView({ block: 'nearest' });
  const input = $('new-answer');
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
  shown = PAGE;
  render();
  setStatus(answers.length > 1 ? `הועתקו ${answers.length} תשובות להגדרה; הוסיפו תשובה אחרי הפסיק, או שנו את ההגדרה (↩ חוזר לשורה)`
    : 'הועתק לשדות; הוסיפו תשובה אחרי הפסיק, או שנו את ההגדרה (↩ חוזר לשורה)', 'info');
}

// ↩: the list as it was when the row was double-clicked, scrolled to that row
function goBack() {
  if (!backTo) return;
  const { row, filters, scroll } = backTo;
  FILTERS.forEach((id, i) => { $(id).value = filters[i]; });
  shown = backTo.shown;
  backTo = null;
  $('back').hidden = true;
  setStatus('');
  const at = filtered().indexOf(row);
  if (at >= shown) shown = Math.ceil((at + 1) / PAGE) * PAGE;
  render();
  const tr = at >= 0 ? $('rows').children[at] : null;
  if (!tr) { window.scrollTo(0, scroll); return; }
  tr.scrollIntoView({ block: 'center' });
  tr.classList.add('flash');
  setTimeout(() => tr.classList.remove('flash'), 1600);
}

// The page's state (filters, the add form, how much is shown and the scroll)
// is kept for the tab, so going to 🧭 and back finds it as it was
const STATE_KEY = 'collection-state';
const KEPT = FILTERS;

function saveState() {
  try {
    sessionStorage.setItem(STATE_KEY, JSON.stringify({
      values: Object.fromEntries(KEPT.map((id) => [id, $(id).value])), shown, scroll: window.scrollY,
    }));
  } catch { /* storage unavailable: start fresh next time */ }
}

function restoreState() {
  let st = null;
  try { st = JSON.parse(sessionStorage.getItem(STATE_KEY)); } catch { /* ignore */ }
  if (st) {
    for (const id of KEPT) if (typeof st.values?.[id] === 'string') $(id).value = st.values[id];
    shown = Math.max(PAGE, st.shown || PAGE);
  }
  // collection.html#waiting (from 🛠 כלים): open the 📥 waiting view
  if (location.hash === '#waiting') {
    $('state').value = 'waiting';
    history.replaceState(null, '', location.pathname);
    st = null;
  }
  render();
  if (st) window.scrollTo(0, st.scroll || 0);
}

// A spelling suggestion: ✔ writes the answer that way in all its pairs, ✖ dismisses it for good
function suggestionChip(answer) {
  const { suggestion, reason } = suggestions[answer];
  const chip = document.createElement('span');
  chip.className = 'suggestion';
  chip.title = reason;
  const text = document.createElement('span');
  text.textContent = `${suggestion}?`;
  chip.append(text,
    button('✔', `לכתוב „${suggestion}” (בכל ההגדרות של התשובה)`, () => respell(answer, suggestion)),
    button('✖', 'ההצעה שגויה: לא להציע שוב', () => dismiss(answer, suggestion)));
  return chip;
}

async function respell(answer, written) {
  try {
    const { changed } = await api({ action: 'respell', answer, new_answer: written });
    rows.forEach((r) => { if (r.answer === answer) r.answer = written; });
    delete suggestions[answer];
    render();
    setStatus(`נכתב „${written}” (${changed === 1 ? 'הגדרה אחת' : `${changed} הגדרות`})`, 'ok');
  } catch (e) {
    setStatus(e.message, 'error');
  }
}

async function dismiss(answer, suggestion) {
  try {
    await api({ action: 'dismiss', answer, suggestion });
    delete suggestions[answer];
    render();
    setStatus(`ההצעה „${suggestion}” ל-${answer} לא תוצע שוב`, 'ok');
  } catch (e) {
    setStatus(e.message, 'error');
  }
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
      setStatus(`נמחק: ${r.answer} — ${r.clue}` +
        (left ? '' : `. לתשובה ${r.answer} לא נשארו הגדרות, ולכן היא לא תופיע בתשבצים.`), 'ok');
    } catch (e) {
      setStatus(e.message, 'error');
    }
  });
  return b;
}

// ↩ A Wikidata pair out of the collection, back to the candidates (🧭)
async function returnToCandidates(r) {
  try {
    await api({ action: 'return', answer: r.answer, clue: r.clue });
    rows = rows.filter((x) => x !== r);
    render();
    setStatus(`הוחזר למועמדים: ${r.answer} — ${r.clue}`, 'ok');
  } catch (e) {
    setStatus(e.message, 'error');
  }
}

function rowEditor(r, tr) {
  const answer = document.createElement('input');
  answer.className = 'edit-answer';
  answer.value = r.answer;
  const clue = document.createElement('input');
  clue.className = 'edit-clue';
  clue.value = r.clue;
  // The pair's prepared hints (💡 nudge, 💡💡 stronger); both empty clears them
  const before = hints[hintKey(r.answer, r.clue)] || ['', ''];
  const hintInputs = before.map((value, i) => {
    const input = document.createElement('input');
    input.className = 'edit-hint';
    input.value = value;
    input.placeholder = i ? '💡💡 רמז חזק יותר' : '💡 רמז עדין';
    input.title = i ? 'הרמז השני לתשבץ שנוצר (עד 10 מילים)' : 'הרמז הראשון לתשבץ שנוצר: התחום או סוג התשובה';
    return input;
  });
  const saveHints = async (answerNow, clueNow) => {
    const now = hintInputs.map((x) => x.value.trim());
    if (now[0] === before[0] && now[1] === before[1]) return false;
    await api({ action: 'hint', answer: answerNow, clue: clueNow, nudge: now[0], hint: now[1] });
    if (now[0] || now[1]) hints[hintKey(answerNow, clueNow)] = now;
    else delete hints[hintKey(answerNow, clueNow)];
    return true;
  };
  const save = async () => {
    try {
      const old = r.answer;
      if (answer.value.trim() === r.answer && clue.value.trim() === r.clue) {
        // Only the hints changed (or nothing)
        const changed = await saveHints(r.answer, r.clue);
        editing = null;
        render();
        setStatus(changed ? `💡 הרמזים נשמרו: ${r.answer} — ${r.clue}` : '', changed ? 'ok' : '');
        return;
      }
      const { row, respelled } = await api({ action: 'edit', answer: r.answer, clue: r.clue,
        new_answer: answer.value, new_clue: clue.value });
      // The hints moved with the pair (the helper keeps them); edited here, they're saved as edited
      const oldKey = hintKey(r.answer, r.clue);
      const newKey = hintKey(row.answer, row.clue);
      if (oldKey !== newKey && hints[oldKey] && !hints[newKey]) {
        hints[newKey] = hints[oldKey];
        delete hints[oldKey];
      }
      await saveHints(row.answer, row.clue);
      // A new spelling of the same answer is applied to all its pairs
      if (respelled) rows.forEach((x) => { if (x.answer === old) x.answer = row.answer; });
      Object.assign(r, row);
      if (row.answer !== old) delete suggestions[old];
      editing = null;
      render();
      setStatus(`נשמר: ${r.answer} — ${r.clue}`
        + (respelled ? ` (הכתיב עודכן גם ב-${respelled === 1 ? 'הגדרה נוספת' : `${respelled} הגדרות נוספות`})` : ''), 'ok');
    } catch (e) {
      setStatus(e.message, 'error');
    }
  };
  const cancel = () => { editing = null; render(); setStatus(''); };
  [answer, clue, ...hintInputs].forEach((input) => input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') save();
    if (e.key === 'Escape') cancel();
  }));
  cell(tr, 'answer', answer);
  cell(tr, 'len', String(gridForm(r.answer).length));
  const clueCell = cell(tr, 'clue', clue);
  clueCell.append(...hintInputs);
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
    if (on) unwanted.add(gridForm(answer)); else unwanted.delete(gridForm(answer));
    render();
    setStatus(on ? `${answer} לא תופיע בתשבצים חדשים (נוספה ל-tools/unwanted-words)`
      : `${answer} חזרה לשימוש`, 'ok');
  } catch (e) {
    setStatus(e.message, 'error');
  }
}

// ===== 🧩 Expanding the collection =====
// The "🧩 להרחבה" view lists clues that name a category (one row per clue,
// with its answers), most answers first. 🔎 asks the helper (Claude, then a
// Hebrew Wikipedia check) for more answers; the ticked ones are added with
// the same clue. ✔ סיימתי takes a clue out of the list (data/expand-done.tsv).
let expandClues = null;          // [{clue, answers}] from the helper, or null before loading
const panels = new Map();        // clue → { loading, suggestions, note, seen, ticked: Set, error }

async function loadExpandable() {
  try {
    expandClues = (await api({ action: 'expandable' })).clues;
  } catch (e) {
    expandClues = [];
    setStatus(`לא ניתן לטעון: ${e.message}`, 'error');
  }
  render();
}

function expandFiltered() {
  const { parts, clue: clueText } = fieldFilter();
  const len = Number($('len').value) || 0;
  return (expandClues || []).filter((e) => {
    const grids = e.answers.map(gridForm);
    if (clueText && !e.clue.includes(clueText)) return false;
    if (parts.length && !e.answers.some((a) => answerMatches(parts, a))) return false;
    if (len && !grids.some((g) => g.length === len)) return false;
    return true;
  });
}

function expandRow(e) {
  const tr = document.createElement('tr');
  tr.className = 'expand-row' + (e.done ? ' visited' : '');
  const td = document.createElement('td');
  td.colSpan = 6;
  const head = document.createElement('div');
  head.className = 'expand-head';
  const clue = document.createElement('b');
  clue.textContent = e.clue;
  const count = document.createElement('span');
  count.className = 'expand-count';
  count.textContent = `${e.answers.length} ${e.answers.length === 1 ? 'תשובה' : 'תשובות'}`;
  const actions = document.createElement('span');
  actions.className = 'actions';
  const panel = panels.get(e.clue);
  actions.append(
    button(panel ? '✖ סגירה' : '🔎 עוד תשובות', panel ? 'סגירת ההצעות' : 'הצעות לתשובות נוספות להגדרה (Claude, ובדיקה בוויקיפדיה)',
      () => { if (panels.has(e.clue)) panels.delete(e.clue); else suggest(e, []); render(); }),
    e.done
      ? button('↩ לא נבדקה', 'להחזיר את ההגדרה למקומה ברשימה, בלי הסימון', () => markDone(e, false))
      : button('✔ סיימתי', 'לסמן שההגדרה נבדקה: היא עוברת לסוף הרשימה, עם התאריך (אפשר לחזור אליה)', () => markDone(e, true)),
  );
  head.append(clue, count);
  if (e.done) {
    const badge = document.createElement('span');
    badge.className = 'tag visited-tag';
    badge.textContent = `✔ נבדקה ${e.done.split('-').reverse().join('.')}`;
    head.append(badge);
  }
  head.append(actions);
  const answers = document.createElement('div');
  answers.className = 'expand-answers';
  e.answers.forEach((a) => {
    const t = document.createElement('span');
    t.className = 'tag answer-tag';
    t.textContent = a;
    answers.append(t);
  });
  td.append(head, answers);
  if (panel) td.append(panelView(e, panel));
  tr.append(td);
  return tr;
}

function panelView(e, panel) {
  const box = document.createElement('div');
  box.className = 'expand-panel';
  if (panel.loading) {
    box.textContent = '⏳ מחפש תשובות נוספות… (עד דקה)';
    return box;
  }
  if (panel.error) {
    box.textContent = panel.error;
    box.classList.add('error');
    return box;
  }
  if (!panel.suggestions.length) {
    box.textContent = 'לא נמצאו תשובות נוספות' + (panel.note ? ` (${panel.note})` : '');
  }
  const list = document.createElement('ul');
  panel.suggestions.forEach((s) => {
    const li = document.createElement('li');
    if (!s.article) li.className = 'doubtful';
    const label = document.createElement('label');
    const box2 = document.createElement('input');
    box2.type = 'checkbox';
    box2.checked = panel.ticked.has(s.answer);
    box2.addEventListener('change', () => {
      if (box2.checked) panel.ticked.add(s.answer); else panel.ticked.delete(s.answer);
      render();
    });
    const name = document.createElement('span');
    name.className = 'answer';
    name.textContent = s.answer;
    const len = document.createElement('span');
    len.className = 'len';
    len.textContent = ` (${s.length})`;
    label.append(box2, name, len);
    li.append(label);
    if (s.article) {
      const link = document.createElement('a');
      link.href = `https://he.wikipedia.org/wiki/${encodeURIComponent(s.article.replace(/ /g, '_'))}`;
      link.target = '_blank';
      link.rel = 'noopener';
      link.textContent = '🔗';
      link.title = `ויקיפדיה: ${s.article}`;
      li.append(' ', link);
    } else {
      const q = document.createElement('span');
      q.className = 'doubt';
      q.textContent = ' ? אין ערך בוויקיפדיה';
      li.append(q);
    }
    if (s.clues.length) {
      const other = document.createElement('span');
      other.className = 'other-clues';
      other.textContent = ` · באוסף: ${s.clues.join(' / ')}`;
      li.append(other);
    }
    list.append(li);
  });
  box.append(list);
  if (panel.note && panel.suggestions.length) {
    const note = document.createElement('div');
    note.className = 'expand-note';
    note.textContent = panel.note;
    box.append(note);
  }
  const buttons = document.createElement('div');
  buttons.className = 'expand-buttons';
  const add = button(`➕ הוסף מסומנות (${panel.ticked.size})`, 'הוספת התשובות המסומנות לאוסף, עם ההגדרה הזו', () => addTicked(e, panel));
  add.disabled = !panel.ticked.size;
  buttons.append(add, button('🔎 עוד', 'הצעות נוספות (בלי לחזור על אלה)', () => {
    suggest(e, [...panel.seen]);
    render();
  }));
  box.append(buttons);
  return box;
}

async function suggest(e, seen) {
  const panel = { loading: true, suggestions: [], note: '', seen: new Set(seen), ticked: new Set() };
  panels.set(e.clue, panel);
  try {
    const data = await api({ action: 'expand', clue: e.clue, seen });
    panel.suggestions = data.suggestions;
    panel.note = data.note || '';
    data.suggestions.forEach((x) => {
      panel.seen.add(x.answer);
      if (x.article && !x.clues.length) panel.ticked.add(x.answer);   // new words with an article; already in the collection: unticked
    });
    setStatus(`🔎 ${e.clue}: ${data.suggestions.length} הצעות · עלות $${(data.cost || 0).toFixed(3)}`, 'ok');
  } catch (err) {
    panel.error = err.message;
  }
  panel.loading = false;
  if (panels.get(e.clue) === panel) render();
}

async function addTicked(e, panel) {
  const answers = panel.suggestions.map((x) => x.answer).filter((a) => panel.ticked.has(a));
  try {
    const { rows: added } = await api({ action: 'add', answer: answers.join(', '), clue: e.clue });
    rows.push(...added);
    e.answers.push(...added.map((x) => x.answer));
    panels.delete(e.clue);
    sortExpand();
    setStatus(`נוספו ל"${e.clue}": ${added.map((x) => x.answer).join(', ')}`, 'ok');
    render();
  } catch (err) {
    setStatus(err.message, 'error');
  }
}

function sortExpand() {
  expandClues.sort((a, b) => Boolean(a.done) - Boolean(b.done) || b.answers.length - a.answers.length
    || a.clue.localeCompare(b.clue, 'he'));
}

// ✔ סיימתי: the clue was visited; it moves to the end of the list, marked with
// the date, and can still be opened again (↩ unmarks it)
async function markDone(e, on) {
  try {
    await api({ action: 'expand_done', clue: e.clue, on });
    e.done = on ? new Date().toLocaleDateString('sv') : '';
    panels.delete(e.clue);
    sortExpand();
    setStatus(on ? `✔ "${e.clue}" סומנה כנבדקה ועברה לסוף הרשימה` : `↩ "${e.clue}" חזרה למקומה ברשימה`, 'ok');
    render();
  } catch (err) {
    setStatus(err.message, 'error');
  }
}

// ===== 📥 Wikipedia items waiting for review =====
// add-wikipedia.py --preview leaves its results in data/wikipedia-preview.tsv;
// here each is adopted (✔, into the collection, with the clue as edited) or
// rejected (✖, to the skipped list). Claude's own rejections are listed apart.
let waiting = null;            // { items, stats } from the helper, or null before loading
let waitingCategory = '';
let confirmAll = '';           // 'adopt' | 'reject' after the first click on a "…all" button

async function loadWaiting() {
  try {
    const { max_len, words } = runOptions();
    waiting = await api({ action: 'waiting', max_len, words });
    fillRunCategories();
  } catch (e) {
    waiting = { items: [], stats: [] };
    setStatus(`לא ניתן לטעון: ${e.message}`, 'error');
  }
  render();
}

function waitingShown() {
  const { parts, clue: clueText } = fieldFilter();
  return waiting.items.filter((x) => (!waitingCategory || x.category === waitingCategory)
    && answerMatches(parts, x.title)
    && (!clueText || x.clue.includes(clueText) || x.definition.includes(clueText)));
}

function waitingHeader(shown) {
  const tr = document.createElement('tr');
  tr.className = 'waiting-head';
  const td = document.createElement('td');
  td.colSpan = 6;
  const bar = document.createElement('div');
  bar.className = 'waiting-bar';
  const select = document.createElement('select');
  select.append(new Option('כל הקטגוריות', ''));
  [...new Set(waiting.items.map((x) => x.category))].sort().forEach((c) => select.append(new Option(c, c)));
  select.value = waitingCategory;
  select.addEventListener('change', () => { waitingCategory = select.value; confirmAll = ''; render(); });
  const kept = shown.filter((x) => x.verdict === 'keep');
  const adoptAll = button(confirmAll === 'adopt' ? `לאשר: לאמץ ${kept.length}?` : `✔ אמץ את כל המוצגים (${kept.length})`,
    'הוספת כל ההצעות המוצגות לאוסף (לחיצה שנייה מאשרת)', () => allWaiting('adopt', kept));
  const rejectAll = button(confirmAll === 'reject' ? `לאשר: לדחות ${kept.length}?` : `✖ דחה את כל המוצגים (${kept.length})`,
    'דחיית כל ההצעות המוצגות (לא יוצעו שוב; לחיצה שנייה מאשרת)', () => allWaiting('reject', kept));
  adoptAll.disabled = rejectAll.disabled = !kept.length;
  bar.append(select, adoptAll, rejectAll);
  td.append(bar);
  tr.append(td);
  return tr;
}

function waitingRow(x) {
  const tr = document.createElement('tr');
  tr.className = 'waiting-row';
  // The answer as it will be written (the article's title; edit it, e.g. to
  // drop a leading ה). Edits are kept on the item, so "adopt all" uses them too.
  const answerInput = document.createElement('input');
  answerInput.className = 'edit-answer';
  answerInput.value = x.written ?? x.title;
  answerInput.title = `התשובה כפי שתיכנס לאוסף (שם הערך: ${x.title}); אפשר לערוך, למשל להשמיט ה' בהתחלה`;
  const answer = cell(tr, 'answer', answerInput);
  const link = document.createElement('a');
  link.href = `https://he.wikipedia.org/wiki/${encodeURIComponent(x.title.replace(/ /g, '_'))}`;
  link.target = '_blank';
  link.rel = 'noopener';
  link.textContent = ' 🔗';
  link.title = 'הערך בוויקיפדיה';
  answer.append(link);
  const lenCell = cell(tr, 'len', String(gridForm(answerInput.value).length));
  const clue = document.createElement('input');
  clue.className = 'edit-clue';
  clue.value = x.edited ?? x.clue;
  clue.placeholder = 'הגדרה';
  answerInput.addEventListener('input', () => {
    x.written = answerInput.value;
    lenCell.textContent = String(gridForm(answerInput.value).length);
  });
  clue.addEventListener('input', () => { x.edited = clue.value; });
  [answerInput, clue].forEach((input) => input.addEventListener('keydown', (e) => { if (e.key === 'Enter') adoptWaiting(x); }));
  const clueCell = cell(tr, 'clue', clue);
  const def = document.createElement('div');
  def.className = 'waiting-def';
  def.textContent = x.verdict === 'reject' ? `Claude דחה: ${x.reason} · ${x.definition}` : x.definition;
  clueCell.append(def);
  const tag = document.createElement('span');
  tag.className = 'tag wikipedia';
  tag.textContent = x.category;
  const sourceCell = cell(tr, 'source', tag);
  if (runNewSince && x.date >= runNewSince) {
    const fresh = document.createElement('span');
    fresh.className = 'tag new';
    fresh.textContent = 'חדש';
    fresh.title = 'מההרצה האחרונה';
    sourceCell.append(fresh);
  }
  cell(tr, 'where', x.date);
  const actions = cell(tr, 'actions', '');
  actions.append(button('✔', 'אימוץ: הוספה לאוסף עם התשובה וההגדרה (Enter)', () => adoptWaiting(x)),
    button('✖', 'דחייה: לא יוצע שוב', () => rejectWaiting(x)));
  return tr;
}

// The item as edited on the page (answer and clue), or as suggested
const adoptBody = (x) => ({ action: 'adopt', answer: x.answer, clue: x.edited ?? x.clue, new_answer: x.written ?? x.title });

async function adoptWaiting(x) {
  try {
    const { row } = await api(adoptBody(x));
    rows.push(row);
    waiting.items = waiting.items.filter((y) => y !== x);
    setStatus(`✔ נוסף: ${row.answer} — ${row.clue}`, 'ok');
    render();
  } catch (e) {
    setStatus(`${x.title}: ${e.message}`, 'error');
  }
}

async function rejectWaiting(x) {
  try {
    await api({ action: 'reject_waiting', answer: x.answer });
    waiting.items = waiting.items.filter((y) => y !== x);
    setStatus(`✖ נדחה: ${x.title}`, 'ok');
    render();
  } catch (e) {
    setStatus(`${x.title}: ${e.message}`, 'error');
  }
}

async function allWaiting(what, list) {
  if (confirmAll !== what) { confirmAll = what; render(); return; }
  confirmAll = '';
  let done = 0;
  const failed = [];
  for (const x of list) {
    try {
      if (what === 'adopt') rows.push((await api(adoptBody(x))).row);
      else await api({ action: 'reject_waiting', answer: x.answer });
      waiting.items = waiting.items.filter((y) => y !== x);
      done++;
    } catch (e) {
      failed.push(`${x.title} (${e.message})`);
    }
  }
  setStatus(`${what === 'adopt' ? '✔ נוספו' : '✖ נדחו'} ${done}` + (failed.length ? ` · לא הצליחו: ${failed.join(', ')}` : ''),
    failed.length ? 'error' : 'ok');
  render();
}

// ----- ▶ The run form: add-wikipedia --preview, through the helper -----
const RUN_KEY = 'wiki-run';
const RUN_FIELDS = ['run-category', 'run-count', 'run-maxlen', 'run-words'];
let runNewSince = '';     // items saved since this time are marked "חדש"
let runSeen = 0;          // log lines shown so far
let runTimer = null;
let runStatus = 'idle';
let runLogClosed = false; // ✖ on the output box: hidden until the next run

// The form's numbers, kept within the helper's limits (an empty field: the default)
function runOptions() {
  const num = (id, low, high, dflt) => Math.min(high, Math.max(low, Math.round(Number($(id).value)) || dflt));
  return { category: $('run-category').value, count: num('run-count', 1, 200, 50),
    max_len: num('run-maxlen', 7, 12, 7), words: num('run-words', 1, 3, 1) };
}

function fillRunCategories() {
  const sel = $('run-category');
  const keep = sel.value || sessionStorage.getItem(RUN_KEY) && JSON.parse(sessionStorage.getItem(RUN_KEY))['run-category'];
  sel.replaceChildren(...(waiting?.stats || []).map((c) => new Option(`${c.category} (${c.left.toLocaleString('he')} נותרו)`, c.category)));
  if (keep && [...sel.options].some((o) => o.value === keep)) sel.value = keep;
}

// Length or words changed: the "left" counts for those rules
let statsTimer = null;
function refreshRunStats() {
  clearTimeout(statsTimer);
  statsTimer = setTimeout(async () => {
    const { max_len, words } = runOptions();
    try {
      const data = await api({ action: 'waiting', max_len, words });
      waiting.stats = data.stats;
      fillRunCategories();
      render();
    } catch (e) { /* keep the old counts */ }
  }, 400);
}

function showRun(p) {
  if (p.tool && p.tool !== 'wikipedia') {
    // Another tool (🛠 כלים) is running: one run at a time
    const other = p.status === 'running';
    runStatus = other ? 'other' : 'idle';
    $('run-btn').disabled = other;
    $('run-summary').textContent = other ? '⏳ כלי אחר רץ כעת (🛠 כלים); אפשר להריץ כשיסתיים' : '';
    $('run-summary').className = 'hint';
    return;
  }
  $('run-btn').disabled = false;
  const log = $('run-log');
  if (p.lines.length) {
    if (!runLogClosed) $('run-output').hidden = false;
    log.textContent += (log.textContent ? '\n' : '') + p.lines.join('\n');
    log.scrollTop = log.scrollHeight;
  }
  runSeen = p.total;
  runStatus = p.status;
  const running = p.status === 'running';
  $('run-btn').textContent = running ? '⏹ עצירה' : '▶ הרץ';
  $('run-btn').classList.toggle('primary', !running);
  RUN_FIELDS.forEach((id) => { $(id).disabled = running; });
  const m = p.summary.match(/suggested (\d+), rejected (\d+)(?:, cost \$([\d.]+))?/);
  const sum = $('run-summary');
  if (running) { sum.textContent = '⏳ רץ… (אפשר לעזוב את הדף ולחזור)'; sum.className = 'hint'; }
  else if (p.status === 'done') { sum.textContent = m ? `✔ הסתיים: ${m[1]} הצעות, ${m[2]} נדחו על ידי Claude · $${m[3]}` : '✔ הסתיים'; sum.className = 'hint ok'; }
  else if (p.status === 'stopped') { sum.textContent = `⏹ נעצר${m ? `: נשמרו ${m[1]} הצעות ו-${m[2]} דחיות` : ''}`; sum.className = 'hint'; }
  else if (p.status === 'error') { sum.textContent = '⚠️ ההרצה נכשלה: ראו את הפלט למטה'; sum.className = 'hint error'; }
}

async function pollRun() {
  clearTimeout(runTimer);
  try {
    const before = runStatus;
    const p = await api({ action: 'progress', since: runStatus === 'other' ? 0 : runSeen });
    if (runStatus === 'other' && p.tool === 'wikipedia') runSeen = 0;
    showRun(p);
    if (p.status === 'running') {
      runTimer = setTimeout(pollRun, 2000);
    } else if (before === 'running' && p.tool === 'wikipedia') {
      // Finished: the new items, marked, at the top
      runNewSince = p.started;
      waiting = null;
      loadWaiting();
    }
  } catch (e) {
    runTimer = setTimeout(pollRun, 5000);
  }
}

async function runOrStop(e) {
  e.preventDefault();
  try {
    if (runStatus === 'running') {
      await api({ action: 'stop' });
      return;
    }
    const opts = runOptions();
    sessionStorage.setItem(RUN_KEY, JSON.stringify(Object.fromEntries(RUN_FIELDS.map((id) => [id, $(id).value]))));
    $('run-log').textContent = '';
    runSeen = 0;
    runLogClosed = false;
    showRun(await api({ action: 'run', ...opts }));
    runSeen = 1;
    runTimer = setTimeout(pollRun, 1500);
  } catch (err) {
    $('run-summary').textContent = err.message;
    $('run-summary').className = 'hint error';
  }
}

function setupRunForm() {
  try {
    const st = JSON.parse(sessionStorage.getItem(RUN_KEY) || '{}');
    ['run-count', 'run-maxlen', 'run-words'].forEach((id) => { if (st[id]) $(id).value = st[id]; });
  } catch { /* defaults */ }
  $('run-panel').addEventListener('submit', runOrStop);
  $('run-log-close').addEventListener('click', () => {
    runLogClosed = true;
    $('run-output').hidden = true;
  });
  ['run-maxlen', 'run-words'].forEach((id) => $(id).addEventListener('change', refreshRunStats));
}

let runChecked = false;   // the first time in the view: is a run already going (started before a reload)?

function renderWaiting() {
  if (!runChecked) {
    runChecked = true;
    api({ action: 'progress', since: 0 }).then((p) => {
      if (p.status === 'idle') return;
      if (p.tool === 'wikipedia' && p.status !== 'running' && !runNewSince) {
        runNewSince = p.started;   // the last run (here or in 🛠 כלים): its items are "חדש"
        if (waiting) render();
      }
      $('run-log').textContent = '';
      showRun(p);
      if (p.status === 'running') runTimer = setTimeout(pollRun, p.tool === 'wikipedia' ? 2000 : 5000);
    }).catch(() => {});
  }
  if (!waiting) { loadWaiting(); return; }
  if (!$('run-category').options.length) fillRunCategories();
  const shown = waitingShown();
  const newest = (a, b) => (b.date || '').localeCompare(a.date || '');   // the latest run first
  const kept = shown.filter((x) => x.verdict === 'keep').sort(newest);
  const refused = shown.filter((x) => x.verdict !== 'keep').sort(newest);
  const out = [waitingHeader(shown), ...kept.map(waitingRow)];
  if (refused.length) {
    // Claude's rejections: collapsed, at the end; ✔ adopts with a clue you type
    const tr = document.createElement('tr');
    tr.className = 'waiting-refused';
    const td = document.createElement('td');
    td.colSpan = 6;
    const toggle = button(`${showRefused ? '▾' : '▸'} נדחו על ידי Claude (${refused.length})`, 'הצגה או הסתרה', () => {
      showRefused = !showRefused;
      render();
    });
    td.append(toggle);
    tr.append(td);
    out.push(tr);
    if (showRefused) out.push(...refused.map(waitingRow));
  }
  $('rows').replaceChildren(...out);
  $('more').hidden = true;
  if (!$('status').textContent || $('status').className === 'info') {
    setStatus(`${kept.length} הצעות ממתינות` + (refused.length ? `, ${refused.length} נדחו על ידי Claude` : ''), 'info');
  }
}
let showRefused = false;

function render() {
  renderStats();
  document.body.classList.toggle('waiting-view', $('state').value === 'waiting');
  if ($('state').value === 'waiting') {
    document.body.classList.remove('expand-view');
    renderWaiting();
    return;
  }
  if ($('state').value === 'expand') {
    if (!expandClues) { loadExpandable(); return; }
    const list = expandFiltered();
    $('rows').replaceChildren(...list.slice(0, shown).map(expandRow));
    $('more').hidden = list.length <= shown;
    $('more').textContent = `הצג עוד (${list.length - shown} נוספות)`;
    document.body.classList.add('expand-view');
    if (!$('status').textContent || $('status').className === 'info') {
      setStatus(`${list.length} הגדרות להרחבה` + (list.length > shown ? `, מוצגות ${shown}` : ''), 'info');
    }
    return;
  }
  document.body.classList.remove('expand-view');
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
  // The add form and filters stay under the page header, and the column
  // titles under them, while scrolling; their heights change as they wrap
  const fit = () => {
    const css = document.documentElement.style;
    css.setProperty('--header-h', `${document.querySelector('header').offsetHeight}px`);
    css.setProperty('--controls-h', `${$('controls').offsetHeight}px`);
  };
  new ResizeObserver(fit).observe(document.querySelector('header'));
  new ResizeObserver(fit).observe($('controls'));
  for (let n = 2; n <= 12; n++) $('len').append(new Option(String(n), String(n)));
  ['new-answer', 'new-clue'].forEach((id) => $(id).addEventListener('input', () => { shown = PAGE; setStatus(''); render(); }));
  $('clear').addEventListener('click', () => {
    $('new-answer').value = '';
    $('new-clue').value = '';
    copiedFrom = null;
    shown = PAGE;
    setStatus('');
    render();
    $('new-answer').focus();
  });
  $('legend-btn').addEventListener('click', () => {
    const open = $('legend').hidden;
    $('legend').hidden = !open;
    $('legend-btn').setAttribute('aria-expanded', String(open));
  });
  ['len', 'source', 'state', 'sort'].forEach((id) => $(id).addEventListener('change', () => { shown = PAGE; setStatus(''); render(); }));
  $('back').addEventListener('click', goBack);
  $('more').addEventListener('click', () => { shown += PAGE; render(); });
  window.addEventListener('pagehide', saveState);
  $('add-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    // Enter while searching (a field empty) doesn't add
    if (!$('new-answer').value.replace(/[,\s]/g, '') || !$('new-clue').value.trim()) {
      setStatus('להוספה: תשובה וגם הגדרה', 'info');
      return;
    }
    try {
      const { rows: added, existing } = await api({ action: 'add', answer: $('new-answer').value, clue: $('new-clue').value });
      rows.push(...added);
      // The list then shows the clue with all its answers (the clue stays in its field)
      $('new-answer').value = '';
      $('new-clue').value = added[0].clue;
      ['len', 'source', 'state'].forEach((id) => { $(id).value = ''; });   // nothing hides the new pairs
      copiedFrom = null;
      render();
      setStatus(`נוסף: ${added.map((x) => x.answer).join(', ')} — ${added[0].clue}`
        + (existing.length ? ` (${existing.length === 1 ? `${existing[0]} כבר הייתה` : `${existing.length} כבר היו`} באוסף)` : ''), 'ok');
      $('new-answer').focus();
    } catch (err) {
      setStatus(err.message, 'error');
    }
  });
  setupRunForm();
  load();
}

setup();
