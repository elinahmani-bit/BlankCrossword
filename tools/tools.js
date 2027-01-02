// 🛠 Tools, in three panes: 1. the tools (search, filter), 2. the selected
// tool's options and its command line, 3. the output: the current run with its
// progress and log, and the earlier runs. Through the local helper
// (helper/hint-server.py, POST /collection: run, progress, stop, run_log,
// tools, waiting), which runs the same command as in a terminal, one run at a
// time.
'use strict';

const API = location.protocol === 'http:' && location.port && location.port !== '8000'
  ? '/collection' : 'http://127.0.0.1:8765/collection';
const KEY = 'tools-v2';
const $ = (id) => document.getElementById(id);
const fmt = (n) => Number(n).toLocaleString('en');

const TOOLS = [
  { id: 'newspaper', icon: '📰', name: 'Newspaper puzzles', kind: 'free', script: 'tools/build-collection.py',
    desc: 'Import newly solved puzzles',
    about: 'Adds the answers and clues of the newspaper puzzles you solved to the collection. Each puzzle is imported once; a puzzle with unsolved words waits until it is finished. No AI.',
    results: ['Added to the collection (source: puzzle); the helper uses them in the next 🎲 puzzle.', '../manage/collection.html', 'Open the collection'] },
  { id: 'wikipedia', icon: '📥', name: 'Wikipedia entries', kind: 'claude', script: 'tools/add-wikipedia.py',
    desc: 'Clues for well-known articles, for review',
    about: 'Picks the best-known Wikipedia articles of a category that fit the rules, and Claude writes a short clue for each, or rejects it. The results wait for your review in 🧭 Candidates.',
    results: ['Waiting for review in 🧭 Candidates (source: ויקיפדיה), the new ones first.', '../manage/candidates.html#wikipedia', 'Review in 🧭'] },
  { id: 'hints', icon: '💡', name: 'Prepared hints', kind: 'claude', script: 'tools/write-hints.py',
    desc: 'Two hints per pair, for generated puzzles',
    about: 'Claude writes an indirect hint and a direct one for each pair, following docs/prompts/hints.md. Solvers see them with 💡 in generated puzzles.',
    results: ['Saved in data/hints.tsv; shown in 📚 with 💡 and editable there.', '../manage/collection.html', 'Open the collection'] },
  { id: 'review', icon: '🔤', name: 'Spelling suggestions', kind: 'free', script: 'tools/review-answers.py',
    desc: 'Answers probably written differently',
    about: 'Checks every answer against Wikipedia and Wiktionary titles and suggests how it is written: a space, a geresh, a final letter. No AI.',
    results: ['Listed in 📚: מצב → הצעות כתיב, where you accept or dismiss each.', '../manage/collection.html', 'Open the collection'] },
  { id: 'wikidata', icon: '🧭', name: 'Wikidata candidates', kind: 'free', script: 'tools/wikidata-download.py',
    desc: 'Well-known items per category',
    about: 'Downloads the items of each category from Wikidata, best known first, for the 🧭 candidates page. Your decisions there are kept. No AI.',
    results: ['Shown on the 🧭 candidates page.', '../manage/candidates.html', 'Open candidates'] },
  { id: 'lengths', icon: '📊', name: 'Answer lengths', kind: 'free', report: true, script: 'tools/answer-lengths.py',
    desc: 'Desired vs. actual, per length',
    about: 'The mix of word lengths a generated grid asks for (desired), against the mix of the collection\'s usable answers (actual). Where actual is below desired, the same short words keep coming back. No AI.',
    results: ['A report only: nothing is changed. Short answers come from 📥 Wikipedia entries with a short length range.', '../manage/collection.html', 'Open the collection'] },
];
const BY_ID = Object.fromEntries(TOOLS.map((t) => [t.id, t]));
const MODELS = [['sonnet', 'Sonnet'], ['opus', 'Opus'], ['haiku', 'Haiku']];

// State
let state = { tool: 'wikipedia', filter: 'all', opts: {
  wikipedia: { category: '', count: 50, min_len: 3, max_len: 7, words: 1 },
  hints: { count: 50, model: 'sonnet', random: false, redo: false },
  review: {},
  wikidata: { only: [] },
  newspaper: { include_unfinished: false },
}, clearedBefore: 0 };   // clearedBefore: runs started before it are hidden (Clear)
let info = null;          // the helper's counts (tools action)
let wikiStats = [];       // categories with what's left, for the chosen length and words
let waitingCount = null;
let run = null;           // the last progress reply
let lines = [];           // the current run's log
let timer = null;
let pastLogs = {};        // index → lines, loaded when opened
let lengths = null;       // the 📊 report (lengths action)
let lengthsError = '';

try {
  const saved = JSON.parse(sessionStorage.getItem(KEY) || '{}');
  state = { ...state, ...saved, opts: { ...state.opts, ...(saved.opts || {}) } };
} catch { /* defaults */ }
const save = () => sessionStorage.setItem(KEY, JSON.stringify(state));

async function api(body) {
  const res = await fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
  return data;
}

function el(tag, props = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, '');
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  e.append(...children.flat().filter((c) => c != null && c !== false));
  return e;
}

const running = () => run?.status === 'running';

// ----- 1. Tools -----
function metric(t) {
  if (!info) return '';
  if (t.id === 'wikipedia') return waitingCount == null ? '' : `${fmt(waitingCount)} waiting for review`;
  if (t.id === 'hints') return `${fmt(info.hints_pending)} of ${fmt(info.pairs)} pairs without hints`;
  if (t.id === 'review') return `${fmt(info.suggestions)} open suggestion${info.suggestions === 1 ? '' : 's'}`;
  if (t.id === 'wikidata') return `${fmt(info.wikidata.reduce((a, c) => a + c.count, 0))} candidates`;
  if (t.id === 'lengths') {
    if (!lengths || lengths === 'loading') return lengthsError ? 'Not counted: see the error' : '';
    const most = mostNeeded(lengths)[0];
    return most ? `Most needed: ${most.label} letters (+${fmt(most.to_add)})` : 'Every length has its share';
  }
  if (t.id === 'newspaper') {
    const ready = info.newspaper.new.filter((p) => !p.unsolved).length;
    const unfinished = info.newspaper.new.length - ready;
    return `${ready ? `${ready} new to import` : 'Nothing new'}${unfinished ? ` · ${unfinished} unfinished` : ''}`;
  }
  return '';
}

function renderList() {
  const q = $('search').value.trim().toLowerCase();
  const shown = TOOLS.filter((t) => (state.filter === 'all' || t.kind === state.filter)
    && (!q || `${t.name} ${t.desc} ${t.about} ${t.script}`.toLowerCase().includes(q)));
  $('tool-count').textContent = `${TOOLS.length} available`;
  document.querySelectorAll('.filters button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.filter === state.filter)));
  const list = $('tool-list');
  if (!shown.length) { list.replaceChildren(el('li', { class: 'empty', text: 'No tool matches.' })); return; }
  list.replaceChildren(...shown.map((t) => {
    const last = run && run.tool === t.id ? run.status : (run?.history || []).find((h) => h.tool === t.id)?.status;
    return el('li', { class: 'tool-item', role: 'option', 'aria-selected': String(t.id === state.tool), tabindex: '0',
      onclick: () => select(t.id), onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(t.id); } } },
    el('span', { class: 'tool-icon', 'aria-hidden': 'true', text: t.icon }),
    el('span', {},
      el('div', { class: 'tool-name' }, t.name, !t.report && el('span', { class: `dot ${last || ''}`, title: last ? `Last run: ${STATUS_TEXT[last]}` : 'Not run yet' })),
      el('div', { class: 'tool-desc', text: t.desc }),
      el('div', { class: 'tool-foot' }, el('span', { class: 'tool-metric', text: metric(t) }),
        el('span', { class: `chip ${t.kind === 'claude' ? 'amber' : 'green'}`, text: t.kind === 'claude' ? '$ Claude' : 'Free' }))));
  }));
}

function select(id) {
  state.tool = id;
  save();
  renderList();
  renderStage();
}

// ----- 2. Run -----
function command(t) {
  const o = state.opts[t.id];
  const parts = ['python3', t.script];
  if (t.id === 'wikipedia') parts.push('--preview', '--category', o.category ? `"${o.category}"` : '…', '--count', o.count, '--min-len', o.min_len ?? 3, '--max-len', o.max_len, '--words', o.words);
  if (t.id === 'hints') { parts.push('--count', o.count, '--model', o.model); if (o.random) parts.push('--random'); if (o.redo) parts.push('--redo'); }
  if (t.id === 'wikidata' && o.only.length) parts.push('--only', `"${o.only.join(',')}"`);
  if (t.id === 'newspaper' && o.include_unfinished) parts.push('--include-unfinished');
  return parts.join(' ');
}

function numberField(id, label, value, min, max, onChange, hint) {
  const input = el('input', { type: 'number', id, min, max, value });
  input.addEventListener('change', () => {
    const v = Math.min(max, Math.max(min, Math.round(Number(input.value)) || min));
    input.value = v;
    onChange(v);
  });
  return [el('label', { for: id, text: label }), el('div', { class: 'field' }, input, hint && el('span', { class: 'hint', text: hint }))];
}

function lengthInput(id, value, onChange) {
  const input = el('input', { type: 'number', id, min: 2, max: 12, value, 'aria-label': id === 'p-minlen' ? 'Shortest answer' : 'Longest answer' });
  input.addEventListener('change', () => {
    const v = Math.min(12, Math.max(2, Math.round(Number(input.value)) || 2));
    input.value = v;
    onChange(v);
  });
  return input;
}

function switchField(label, checked, onChange, note) {
  const input = el('input', { type: 'checkbox', role: 'switch' });
  input.checked = checked;
  input.addEventListener('change', () => onChange(input.checked));
  return el('label', { class: 'switch' }, input, label, note && el('small', { text: note }));
}

function section(title, peek, open, ...body) {
  const d = el('details', { class: 'section' }, el('summary', {}, title, peek && el('span', { class: 'peek', text: peek })),
    el('div', { class: 'section-body' }, ...body));
  d.open = open;
  return d;
}

function params(t) {
  const o = state.opts[t.id];
  const changed = () => { save(); refreshCommand(); };
  if (t.id === 'wikipedia') {
    const sel = el('select', { id: 'p-category', dir: 'rtl' });
    const fill = () => {
      sel.replaceChildren(...wikiStats.map((c) => el('option', { value: c.category, text: `${c.category} · ${fmt(c.left)}` })));
      if (!wikiStats.some((c) => c.category === o.category)) o.category = wikiStats[0]?.category || '';
      sel.value = o.category;
    };
    fill();
    sel.addEventListener('change', () => { o.category = sel.value; changed(); });
    const restat = async () => {
      changed();
      const hint = $('p-cat-hint');
      if (hint) hint.textContent = 'counting the entries left…';
      await loadWikiStats();
      fill();
      if (hint) hint.textContent = `entries left for ${o.min_len ?? 3}–${o.max_len} letters`;
      refreshCommand();
    };
    return el('div', { class: 'fields' },
      el('label', { for: 'p-category', text: 'Category' }), el('div', { class: 'field' }, sel, el('span', { class: 'hint', id: 'p-cat-hint', text: `entries left for ${o.min_len ?? 3}–${o.max_len} letters` })),
      ...numberField('p-count', 'How many', o.count, 1, 200, (v) => { o.count = v; changed(); }, 'entries, up to 200'),
      el('label', { for: 'p-minlen', text: 'Answer length' }), el('div', { class: 'field' },
        lengthInput('p-minlen', o.min_len ?? 3, (v) => { o.min_len = v; if (o.max_len < v) { o.max_len = v; $('p-maxlen').value = v; } restat(); }),
        el('span', { class: 'hint', text: 'to' }),
        lengthInput('p-maxlen', o.max_len, (v) => { o.max_len = v; if ((o.min_len ?? 3) > v) { o.min_len = v; $('p-minlen').value = v; } restat(); }),
        el('span', { class: 'hint', text: 'letters (2–12); short ones are the scarcest: try 2 to 4' })),
      ...numberField('p-words', 'Words', o.words, 1, 3, (v) => { o.words = v; restat(); }, 'in the article title (Dead Sea: 2)'));
  }
  if (t.id === 'hints') {
    const seg = el('div', { class: 'seg', role: 'group', 'aria-label': 'Model' }, ...MODELS.map(([v, name]) => el('button', {
      type: 'button', 'aria-pressed': String(o.model === v), text: name,
      onclick: (e) => { o.model = v; seg.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b === e.currentTarget))); changed(); } })));
    return el('div', { class: 'fields' },
      ...numberField('p-count', 'How many', o.count, 1, 10000, (v) => { o.count = v; changed(); }, info ? `${fmt(info.hints_pending)} pairs have none yet` : ''),
      el('label', { text: 'Model' }), el('div', { class: 'field' }, seg, el('span', { class: 'hint', text: 'Sonnet: the default; Opus costs more' })),
      el('label', { text: 'Options' }), el('div', { class: 'field' },
        switchField('Random', o.random, (v) => { o.random = v; changed(); }, 'not in collection order'),
        switchField('Redo', o.redo, (v) => { o.redo = v; changed(); }, 'also pairs with hints')));
  }
  if (t.id === 'newspaper') {
    const paper = info?.newspaper || { folder: '', new: [] };
    const list = paper.new.length
      ? el('ul', { class: 'puzzles' }, ...paper.new.map((p) => el('li', {},
        el('span', { class: 'pz-name', text: p.name }),
        el('span', { class: `chip ${p.unsolved ? 'amber' : 'green'}`,
          text: p.unsolved ? `${p.unsolved} unsolved · ${p.pairs} pairs solved` : `${p.pairs} pairs` }))))
      : el('p', { class: 'note', text: 'No new puzzles: every solved puzzle in the folder is imported already.' });
    return el('div', { class: 'fields' },
      el('label', { text: 'Folder' }), el('div', { class: 'field' }, el('code', { class: 'path', text: paper.folder })),
      el('label', { text: 'New' }), el('div', { class: 'field' }, list),
      el('label', { text: 'Options' }), el('div', { class: 'field' },
        switchField('Include unfinished', o.include_unfinished, (v) => { o.include_unfinished = v; changed(); }, 'their solved words only; the puzzle is then done')));
  }
  if (t.id === 'review') return el('p', { class: 'note', text: 'No options. Usually a few seconds; a few minutes the first time, or when there are new two-word phrases to count in the Wikipedia dump.' });
  if (t.id === 'wikidata') {
    const cats = info?.wikidata || [];
    const box = el('div', { class: 'cats' }, ...cats.map((c) => {
      const cb = el('input', { type: 'checkbox', value: c.category });
      cb.checked = o.only.includes(c.category);
      cb.addEventListener('change', () => { o.only = [...box.querySelectorAll('input:checked')].map((x) => x.value); status(); changed(); });
      return el('label', {}, cb, el('span', { text: c.category }), el('span', { class: 'n', text: `(${fmt(c.count)})` }));
    }));
    const note = el('span');
    const status = () => { note.textContent = o.only.length ? `${o.only.length} of ${cats.length} selected` : `None selected: all ${cats.length} categories (about 10 minutes)`; };
    status();
    const all = (on) => { box.querySelectorAll('input').forEach((x) => { x.checked = on; }); o.only = on ? cats.map((c) => c.category) : []; status(); changed(); };
    return el('div', {}, el('div', { class: 'cats-bar' }, note, el('button', { type: 'button', class: 'btn small', text: 'All', onclick: () => all(true) }),
      el('button', { type: 'button', class: 'btn small', text: 'None', onclick: () => all(false) })), box,
    el('p', { class: 'note', text: 'Saved after each category: stopping keeps the finished ones; categories not chosen stay as they are.' }));
  }
  return null;
}

function refreshCommand() {
  const c = document.querySelector('#stage .cmd code');
  if (c) c.textContent = command(BY_ID[state.tool]);
}

function renderStage() {
  const t = BY_ID[state.tool];
  $('stage-kind').className = `chip ${t.kind === 'claude' ? 'amber' : 'green'}`;
  $('stage-kind').textContent = t.kind === 'claude' ? 'Uses Claude · costs money' : 'Free · no AI';
  const copy = el('button', { type: 'button', class: 'btn small', text: 'Copy',
    onclick: async (e) => { await navigator.clipboard.writeText(command(t)); e.target.textContent = 'Copied'; setTimeout(() => { e.target.textContent = 'Copy'; }, 1200); } });
  const title = el('div', { class: 'stage-title' }, el('span', { class: 'tool-icon', 'aria-hidden': 'true', text: t.icon }),
    el('div', {}, el('h3', { text: t.name }), el('p', { text: t.about })));
  if (t.report) {
    $('stage').replaceChildren(title, el('div', { class: 'label', text: 'Desired vs. actual' }), lengthsView(),
      section('Command line', 'the same report in a terminal', false, el('div', { class: 'cmd' }, el('code', { text: command(t) }), copy)));
    renderRunButton();
    return;
  }
  $('stage').replaceChildren(
    title,
    el('div', { class: 'label', text: 'Parameters' }),
    section(`${t.name} settings`, '', true, params(t)),
    section('Command line', 'the same run in a terminal', false, el('div', { class: 'cmd' }, el('code', { text: command(t) }), copy)),
    section('Where the results go', t.results[0], false, el('p', { class: 'note', text: t.results[0] }),
      el('a', { class: 'btn small', href: t.results[1], text: `${t.results[2]} →` })));
  renderRunButton();
}

function renderRunButton() {
  const t = BY_ID[state.tool];
  const btn = $('run-btn');
  if (t.report) {
    btn.className = 'btn primary';
    btn.disabled = lengths === 'loading';
    btn.replaceChildren('↻ Recalculate');
    $('run-note').textContent = 'Reads the collection again · Ctrl Enter';
    return;
  }
  if (running()) {
    const mine = run.tool === t.id;
    btn.className = mine ? 'btn danger' : 'btn primary';
    btn.disabled = !mine;
    btn.replaceChildren(mine ? '■ Stop' : '▶ Run');
    $('run-note').textContent = mine ? 'Stops like Ctrl+C; what was saved stays' : `${BY_ID[run.tool]?.name || run.tool} is running; one run at a time`;
  } else {
    btn.className = 'btn primary';
    btn.disabled = !info;
    btn.replaceChildren(`▶ Run ${t.name}`);
    $('run-note').textContent = t.kind === 'claude' ? 'Ctrl Enter · the cost shows at the end' : 'Ctrl Enter';
  }
  document.querySelectorAll('#stage input, #stage select, #stage .seg button').forEach((x) => { x.disabled = running(); });
}

async function runOrStop(e) {
  e?.preventDefault();
  try {
    if (running() && !BY_ID[state.tool].report) {
      if (run.tool === state.tool) await api({ action: 'stop' });
      return;
    }
    const t = BY_ID[state.tool];
    if (t.report) { await loadLengths(); return; }
    const o = state.opts[t.id];
    const body = { action: 'run', tool: t.id, ...o };
    if (t.id === 'wikipedia' && !o.category) throw new Error('Choose a category');
    lines = [];
    show(await api(body));
    schedule(1200);
  } catch (err) {
    flash(err.message);
  }
}

// ----- 📊 Answer lengths -----
const pct = (x) => `${(100 * x).toFixed(1)}%`;
const isShort = (r) => r.desired - r.actual >= 0.005;   // half a point below its share, or more
const mostNeeded = (rep) => rep.rows.filter((r) => r.to_add > 0 && isShort(r)).sort((a, b) => b.to_add - a.to_add);

async function loadLengths() {
  lengths = 'loading';
  lengthsError = '';
  if (state.tool === 'lengths') renderStage();
  try {
    lengths = await api({ action: 'lengths' });
  } catch (e) {
    lengths = null;
    lengthsError = e.message;
  }
  renderList();
  if (state.tool === 'lengths') renderStage();
}

function lengthsView() {
  if (lengths === 'loading' || (!lengths && !lengthsError)) {
    return el('p', { class: 'note', text: 'Counting… the first time about 20 seconds (300 generated grids), then a moment.' });
  }
  if (!lengths) return el('p', { class: 'note error', text: lengthsError });
  const rep = lengths;
  const need = mostNeeded(rep);
  const short = el('button', { type: 'button', class: 'btn small', text: 'Run Wikipedia entries for 2–4 letters →',
    onclick: () => { Object.assign(state.opts.wikipedia, { min_len: 2, max_len: 4 }); select('wikipedia'); loadWikiStats().then(renderStage); } });
  return el('div', { class: 'lengths' },
    el('p', { class: 'note', text: `${fmt(rep.answers)} usable answers · a generated grid has about ${rep.words_per_puzzle} words (counted in ${rep.patterns} grids).` }),
    lengthsChart(rep),
    el('table', { class: 'len-table' },
      el('caption', { class: 'sr-only', text: 'Answer lengths, desired against actual' }),
      el('thead', {}, el('tr', {}, ...['Letters', 'Per grid', 'Desired', 'Actual', 'Answers', 'Per slot', 'To add'].map((h) => el('th', { scope: 'col', text: h })))),
      el('tbody', {}, ...rep.rows.map((r) => el('tr', { class: isShort(r) ? 'short' : '' },
        el('th', { scope: 'row', text: r.label }), el('td', { text: r.per_puzzle }), el('td', { text: pct(r.desired) }),
        el('td', { text: pct(r.actual) }), el('td', { text: fmt(r.answers) }), el('td', { text: r.per_slot ?? '–' }),
        el('td', { class: r.to_add ? 'add' : '', text: r.to_add ? `+${fmt(r.to_add)}` : '–' }))))),
    el('p', { class: 'note', text: 'Per slot: answers of that length for each slot of it in a grid; low means the same words come back. To add: brings every length to its desired share without removing any.' }),
    need.length ? el('p', { class: 'note' }, `Most needed: ${need.slice(0, 3).map((r) => `${r.label} letters (+${fmt(r.to_add)})`).join(', ')}. `, short) : null);
}

function lengthsChart(rep) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = (tag, attrs = {}, ...kids) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    e.append(...kids);
    return e;
  };
  const W = 560, H = 230, left = 40, right = 8, top = 10, bottom = 28;
  const plotW = W - left - right, plotH = H - top - bottom;
  const max = Math.ceil(Math.max(...rep.rows.flatMap((r) => [r.desired, r.actual])) * 10) / 10;   // to 10%
  const y = (v) => top + plotH - (v / max) * plotH;
  const group = plotW / rep.rows.length, bar = Math.min(22, group / 3), gap = 2;
  const bars = (x, v, cls) => {
    const h = Math.max(0, y(0) - y(v)), r = Math.min(4, h, bar / 2);
    return svg('path', { class: cls, d: `M${x},${y(0)} V${y(0) - h + r} Q${x},${y(0) - h} ${x + r},${y(0) - h} H${x + bar - r} Q${x + bar},${y(0) - h} ${x + bar},${y(0) - h + r} V${y(0)} Z` });
  };
  const root = svg('svg', { viewBox: `0 0 ${W} ${H}`, class: 'len-chart', role: 'img', 'aria-label': 'Bar chart: desired and actual share of each answer length; the table below has the numbers' });
  for (let v = 0; v <= max + 1e-9; v += 0.1) {
    root.append(svg('line', { class: 'grid', x1: left, x2: W - right, y1: y(v), y2: y(v) }),
      svg('text', { class: 'tick', x: left - 6, y: y(v) + 4, 'text-anchor': 'end' }, `${Math.round(v * 100)}%`));
  }
  const tip = el('div', { class: 'len-tip', hidden: true });
  rep.rows.forEach((r, i) => {
    const cx = left + group * i + group / 2;
    const g = svg('g', { class: 'len-group', tabindex: '0' },
      svg('rect', { class: 'hit', x: cx - group / 2, y: top, width: group, height: plotH }),
      bars(cx - bar - gap / 2, r.desired, 'desired'), bars(cx + gap / 2, r.actual, 'actual'),
      svg('text', { class: 'tick', x: cx, y: H - 8, 'text-anchor': 'middle' }, r.label));
    const showTip = () => {
      tip.replaceChildren(el('strong', { text: `${r.label} letters` }),
        el('div', {}, el('span', { class: 'sw desired' }), `Desired ${pct(r.desired)} · ${r.per_puzzle} per grid`),
        el('div', {}, el('span', { class: 'sw actual' }), `Actual ${pct(r.actual)} · ${fmt(r.answers)} answers`),
        el('div', { class: 'muted', text: `${r.per_slot ?? '–'} per slot${r.to_add ? ` · add ${fmt(r.to_add)}` : ''}` }));
      tip.hidden = false;
      tip.style.left = `${(cx / W) * 100}%`;
      tip.style.top = `${(y(Math.max(r.desired, r.actual)) / H) * 100}%`;
      g.classList.add('on');
    };
    const hideTip = () => { tip.hidden = true; g.classList.remove('on'); };
    g.addEventListener('mouseenter', showTip); g.addEventListener('focus', showTip);
    g.addEventListener('mouseleave', hideTip); g.addEventListener('blur', hideTip);
    root.append(g);
  });
  root.append(svg('line', { class: 'axis', x1: left, x2: W - right, y1: y(0), y2: y(0) }));
  return el('figure', { class: 'len-figure' },
    el('div', { class: 'legend' }, el('span', {}, el('span', { class: 'sw desired' }), 'Desired (what grids ask for)'),
      el('span', {}, el('span', { class: 'sw actual' }), 'Actual (the collection)')),
    el('div', { class: 'len-plot' }, root, tip));
}

// ----- 3. Output -----
const SUMMARY = {
  wikipedia: [/suggested (\d+), rejected (\d+)(?:, cost \$([\d.]+))?/, (m) => [`${m[1]} suggested`, `${m[2]} rejected by Claude`, m[3] && `$${m[3]}`]],
  hints: [/written (\d+), failed (\d+), cost \$([\d.]+)/, (m) => [`${fmt(m[1])} written`, m[2] !== '0' && `${m[2]} failed`, `$${m[3]}`]],
  review: [/suggestions (\d+)/, (m) => [`${fmt(m[1])} suggestions`]],
  wikidata: [/candidates (\d+), new (\d+)/, (m) => [`${fmt(m[1])} candidates`, `${fmt(m[2])} downloaded`]],
  newspaper: [/puzzles (\d+), pairs (\d+), waiting (\d+)/, (m) => [m[1] === '0' ? 'nothing new' : `${m[1]} puzzle${m[1] === '1' ? '' : 's'}`,
    m[1] !== '0' && `${fmt(m[2])} new pairs`, m[3] !== '0' && `${m[3]} unfinished waiting`]],
};
function summaryParts(tool, summary) {
  const s = SUMMARY[tool];
  const m = s && summary.match(s[0]);
  return m ? s[1](m).filter(Boolean) : [];
}

function optionsText(tool, o = {}) {
  if (tool === 'wikipedia') return `${o.count} entries · ${o.min_len ?? 3}–${o.max_len} letters · ${o.words} word${o.words > 1 ? 's' : ''} · ${o.category}`;
  if (tool === 'hints') return `${o.count} pairs · ${o.model}`;
  if (tool === 'wikidata') return o.only?.length ? o.only.join(', ') : 'all categories';
  if (tool === 'newspaper') return o.include_unfinished ? 'including unfinished puzzles' : '';
  return '';
}

function elapsed(s) {
  s = Math.round(s || 0);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`;
}

// How far along: batches (Wikipedia, hints), categories (Wikidata); null: unknown
function progressOf(tool, log, options) {
  if (tool === 'wikipedia' || tool === 'hints') {
    const m = [...log].reverse().map((l) => l.match(/batch (\d+) of (\d+)/)).find(Boolean);
    return m ? { pct: (100 * m[1]) / m[2], text: `Batch ${m[1]} of ${m[2]} done` } : { pct: null, text: 'Selecting…' };
  }
  if (tool === 'wikidata') {
    const total = options?.only?.length || info?.wikidata?.length || 24;
    const done = log.filter((l) => /^\S.*: \d+ items/.test(l)).length;
    return { pct: (100 * done) / total, text: `${done} of ${total} categories` };
  }
  return { pct: null, text: 'Working…' };
}

const STATUS_TEXT = { running: 'Running', done: 'Done', stopped: 'Stopped', error: 'Failed' };
const STATUS_ICON = { done: '✓', stopped: '■', error: '!' };

function logBlock(getLines, open, copyable = true) {
  const pre = el('pre');
  const d = el('details', { class: 'log' }, el('summary', {}, 'Output log',
    copyable && el('button', { type: 'button', class: 'btn small', text: 'Copy',
      onclick: async (e) => { e.preventDefault(); await navigator.clipboard.writeText(pre.textContent); e.target.textContent = 'Copied'; setTimeout(() => { e.target.textContent = 'Copy'; }, 1200); } })), pre);
  d.open = open;
  const fill = async () => { pre.textContent = (await getLines()).join('\n'); pre.scrollTop = pre.scrollHeight; };
  if (open) fill();
  d.addEventListener('toggle', () => { if (d.open) fill(); });
  return d;
}

function runCard(r, index) {
  const live = index == null;
  const t = BY_ID[r.tool] || { name: r.tool, icon: '·' };
  const result = summaryParts(r.tool, r.summary || '');
  const card = el('article', { class: `run${live && r.status === 'running' ? ' live' : ''}` },
    el('div', { class: 'run-head' },
      el('span', { class: `status-icon ${r.status}`, 'aria-label': STATUS_TEXT[r.status], text: STATUS_ICON[r.status] || '' }),
      el('span', { class: 'name', text: `${t.icon} ${t.name}` }),
      el('span', { class: 'time', text: `${(r.started || '').slice(11)} · ${elapsed(r.seconds)}` })),
    optionsText(r.tool, r.options) && el('div', { class: 'run-opts', dir: 'ltr', text: optionsText(r.tool, r.options) }));
  if (live && r.status === 'running') {
    const p = progressOf(r.tool, lines, r.options);
    card.append(el('div', { class: `bar${p.pct == null ? ' indeterminate' : ''}` }, el('i', { style: `width:${p.pct ?? 0}%` })),
      el('div', { class: 'run-line' }, el('span', { text: `${p.text} · ${elapsed(r.seconds)} elapsed` }),
        el('button', { type: 'button', class: 'btn small', text: 'Stop', onclick: () => api({ action: 'stop' }).catch((e) => flash(e.message)) })));
  } else {
    const chips = [];
    if (r.status === 'done') chips.push(el('span', { class: 'chip green', text: result.length ? `Success · ${result.join(' · ')}` : 'Success' }));
    if (r.status === 'stopped') chips.push(el('span', { class: 'chip amber', text: 'Stopped · what was saved stays' }));
    if (r.status === 'error') chips.push(el('span', { class: 'chip red', text: 'Failed · see the log' }));
    if (r.status === 'done' && BY_ID[r.tool]) chips.push(el('a', { class: 'btn small', href: BY_ID[r.tool].results[1], text: `${BY_ID[r.tool].results[2]} →` }));
    card.append(el('div', { class: 'run-result' }, ...chips));
  }
  card.append(logBlock(live ? async () => lines.slice(1) : async () => (pastLogs[index] ??= (await api({ action: 'run_log', index })).lines.slice(1)),
    live && (r.status === 'running' || r.status === 'error')));
  return card;
}

function renderRuns() {
  const box = $('runs');
  const cards = [];
  if (run && run.status !== 'idle' && (running() || run.started_at > state.clearedBefore)) cards.push(runCard(run));
  (run?.history || []).forEach((h, i) => { if (h.started_at > state.clearedBefore) cards.push(runCard(h, i)); });
  if (!cards.length) {
    box.replaceChildren(el('div', { class: 'placeholder' }, el('big', { text: '▷' }), 'No runs yet. Choose a tool, set its options and press Run.'));
  } else {
    // Keep open logs open across refreshes
    const open = [...box.querySelectorAll('details.log')].map((d) => d.open);
    box.replaceChildren(...cards);
    box.querySelectorAll('details.log').forEach((d, i) => { if (open[i] !== undefined && open[i] !== d.open) d.open = open[i]; });
  }
  const earlier = (run?.history || []).length;
  $('foot-output').textContent = running() ? `Running: ${BY_ID[run.tool]?.name} · ${elapsed(run.seconds)}`
    : `Idle${earlier ? ` · ${earlier} earlier run${earlier > 1 ? 's' : ''} kept` : ''}`;
  $('foot-output').className = `chip${running() ? ' blue' : ''}`;
}

function show(p) {
  if (!run || p.started_at !== run.started_at) { lines = []; pastLogs = {}; }
  lines.push(...p.lines);
  const before = run?.status;
  run = p;
  renderRuns();
  renderList();
  renderRunButton();
  if (before === 'running' && p.status !== 'running') loadInfo();   // the counts changed
}

function schedule(ms) {
  clearTimeout(timer);
  timer = setTimeout(poll, ms);
}

async function poll() {
  try {
    let p = await api({ action: 'progress', since: lines.length });
    if (run && (p.started_at !== run.started_at || p.total < lines.length)) {
      p = await api({ action: 'progress', since: 0 });   // another run (e.g. from 📚): from its first line
    }
    show(p);
    connected(true);
    schedule(running() ? 1500 : 5000);
  } catch (e) {
    connected(false);
    schedule(5000);
  }
}

function flash(text) {
  $('run-note').textContent = `⚠ ${text}`;
}

function connected(ok) {
  const c = $('conn');
  c.className = `conn ${ok ? 'ok' : 'down'}`;
  c.lastElementChild.textContent = ok ? 'Helper connected' : 'Helper not running: helper/startHint.sh';
}

// ----- Data -----
let statsAsked = 0;   // the latest count asked for: an older answer arriving later is ignored
async function loadWikiStats() {
  const o = state.opts.wikipedia;
  const mine = ++statsAsked;
  try {
    const w = await api({ action: 'waiting', min_len: o.min_len ?? 3, max_len: o.max_len, words: o.words });
    if (mine !== statsAsked) return;
    wikiStats = w.stats;
    waitingCount = w.items.filter((x) => x.verdict === 'keep').length;
  } catch { /* shown by the connection chip */ }
}

async function loadInfo() {
  try {
    [info] = await Promise.all([api({ action: 'tools' }), loadWikiStats()]);
    if (!lengths) loadLengths();
    connected(true);
  } catch (e) {
    connected(false);
  }
  renderList();
  renderStage();
}

// ----- Setup -----
$('search').addEventListener('input', renderList);
document.querySelectorAll('.filters button').forEach((b) => b.addEventListener('click', () => { state.filter = b.dataset.filter; save(); renderList(); }));
$('stage').addEventListener('submit', runOrStop);
$('copy-log').addEventListener('click', async (e) => {
  await navigator.clipboard.writeText(lines.slice(1).join('\n'));
  e.target.textContent = 'Copied';
  setTimeout(() => { e.target.textContent = 'Copy log'; }, 1200);
});
$('clear').addEventListener('click', () => {
  state.clearedBefore = Date.now() / 1000;   // a running run stays shown
  save();
  renderRuns();
});
document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); $('search').focus(); }
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') runOrStop(e);
});

if (!BY_ID[state.tool]) state.tool = 'wikipedia';
renderList();
renderStage();
renderRuns();
loadInfo();
poll();
