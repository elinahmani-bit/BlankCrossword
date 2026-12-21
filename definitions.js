// ===== Definitions Parser =====
// Parses the OCR'd definitions text into horizontal entries (rows א–ל) and
// vertical entries (columns 1–12). Each entry holds the clues of that
// row/column, in order, as separated by "/" in the source text.
//
// OCR output is noisy: label dots become commas/colons, "ד" is read as "ה",
// "11." loses a digit, separators between entries go missing, etc. So rather
// than splitting on a fixed pattern, we collect every plausible marker for
// each expected label, score it (clean marker > garbled marker), and pick the
// highest-scoring sequence of markers that appears in increasing order.

const DEF_ROW_LABELS = 'אבגדהוזחטיכל'.split('');
const DEF_COL_LABELS = Array.from({ length: 12 }, (_, i) => String(i + 1));

// Characters OCR commonly produces instead of a given row label
const OCR_LETTER_CONFUSIONS = {
  'ד': ['ה', 'ר'],
  'ה': ['ח'],
  'ו': ['ז'],
  'י': ['-', '׳'],
  'כ': ['ב'],
};

const HEADER_RE = /(?:^|\s)(אופקי|מאוזן)\s*[:;.,]?/;
const VERT_HEADER_RE = /(?:^|\s)(אנ[כבנ]י|מאונך)\s*[:;.,]?/g;

// The vertical section's header. The word can also appear inside a clue
// ("מתקן הסעה אנכי"), so the best match wins: one with a colon, followed by
// the first label ("1."); among equals, the first.
function findVerticalHeader(text) {
  let best = null;
  let bestScore = -1;
  for (const m of text.matchAll(VERT_HEADER_RE)) {
    const after = text.slice(m.index + m[0].length);
    const score = (/:\s*$/.test(m[0]) ? 2 : 0) + (/^\s*1\s?[.,:]/.test(after) ? 1 : 0);
    if (score > bestScore) {
      best = m;
      bestScore = score;
    }
  }
  return best;
}

function escapeRe(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// All candidate markers for one label: [{ start, end, score }]
// `start` is where the marker begins, `end` where the entry text begins.
function findCandidates(text, label, isNumber) {
  const out = [];
  const add = (re, score) => {
    for (const m of text.matchAll(re)) {
      const start = m.index + m[1].length;
      out.push({ start, end: m.index + m[0].length, score });
    }
  };

  if (isNumber) {
    const n = label;
    // "3." / "3," / "3:" — clean
    add(new RegExp(`(^|[\\s,;/.])${n}\\s?[.,:;](?=\\s|$)`, 'g'), 3);
    // "3 מתנות" — dot missing
    add(new RegExp(`(^|[,;.]\\s*)${n}\\s+(?=[^\\d\\s])`, 'g'), 1.5);
    // "הגולה 9 אמו" — no punctuation at all, mid-line
    add(new RegExp(`(\\s)${n}\\s+(?=[^\\d\\s])`, 'g'), 0.8);
    // "1." standing in for "11." — a dropped digit
    if (n.length === 2) {
      add(new RegExp(`(^|[\\s,;/.])${n[1]}\\s?[.,:;](?=\\s)`, 'g'), 1);
    }
    // Any misread single number with a dot, e.g. "4" for "8"
    add(new RegExp(`(^|[,;.]\\s*)(?!${n}\\b)\\d{1,2}\\s?[.,:;]?\\s+(?=[^\\d\\s])`, 'g'), 0.5);
  } else {
    const L = escapeRe(label);
    // "א." / "ב," / "ו:" / "ו'" / "י;" — clean
    add(new RegExp(`(^|[\\s,;/.])${L}\\s?[.,:;'׳](?=\\s|$)`, 'g'), 3);
    // "ה בעל" after a comma — dot missing
    add(new RegExp(`(^|[,;.]\\s*)${L}\\s+(?=\\S)`, 'g'), 1.5);
    // "אי יווני ו בן" — no punctuation at all, mid-line
    add(new RegExp(`(\\s)${L}\\s+(?=\\S)`, 'g'), 0.8);
    for (const alt of OCR_LETTER_CONFUSIONS[label] || []) {
      const A = escapeRe(alt);
      add(new RegExp(`(^|[\\s,;/.])${A}\\s?[.,:;'׳](?=\\s)`, 'g'), 1);
      add(new RegExp(`(^|[,;.]\\s*)${A}\\s+(?=\\S)`, 'g'), 1);
    }
  }
  return out;
}

// Choose at most one candidate per label, strictly increasing in position,
// maximizing the total score. Returns an array aligned with `labels`
// (null where no marker was found).
function chooseMarkers(text, labels, isNumber) {
  const cands = labels.map(l => findCandidates(text, l, isNumber));

  // best[k] = list of { pos, score, path } states after considering label k
  let states = [{ end: 0, start: -1, score: 0, path: [] }];
  for (let k = 0; k < labels.length; k++) {
    const next = [];
    for (const s of states) {
      // Option: label k not found
      next.push({ ...s, path: [...s.path, null] });
      for (const c of cands[k]) {
        if (c.start >= s.end) {
          next.push({ end: c.end, start: c.start, score: s.score + c.score, path: [...s.path, c] });
        }
      }
    }
    // Prune: for each end position keep only the best score; keep the
    // Pareto frontier (earlier end with higher score dominates).
    next.sort((a, b) => a.end - b.end || b.score - a.score);
    states = [];
    let bestScore = -Infinity;
    for (const s of next) {
      if (s.score > bestScore) {
        states.push(s);
        bestScore = s.score;
      }
    }
  }
  return states.reduce((a, b) => (b.score > a.score ? b : a)).path;
}

// Clues separated by "/", trimmed of stray punctuation, with their
// [start, end) positions (`offset` = position of `raw` in the parsed text)
function splitClues(raw, offset) {
  const out = [];
  let pos = 0;
  for (const part of raw.split('/')) {
    const lead = /^[\s,.;:]*/.exec(part)[0].length;
    const trail = /[\s,.;:\-]*$/.exec(part.slice(lead))[0].length;
    const text = part.slice(lead, part.length - trail);
    if (text) out.push({ text, start: offset + pos + lead, end: offset + pos + part.length - trail });
    pos += part.length + 1;
  }
  return out;
}

// `base` = position of `text` in the parsed text. Positions are mapped back to
// the original OCR text with `toRaw` so the app can point at them.
function extractEntries(text, labels, isNumber, base, toRaw) {
  const markers = chooseMarkers(text, labels, isNumber);
  const next = (k) => markers.slice(k + 1).find(Boolean);
  const prev = (k) => markers.slice(0, k).reverse().find(Boolean);
  return labels.map((label, k) => {
    const m = markers[k];
    const stop = next(k)?.start ?? text.length;
    if (!m) {
      // Not found: its marker must be somewhere between the neighbors found
      const from = prev(k)?.end ?? 0;
      return {
        label, clues: [], clueSpans: [], missing: true,
        zone: { start: toRaw(base + from), end: toRaw(base + stop, true) },
      };
    }
    const clues = splitClues(text.slice(m.end, stop), base + m.end);
    return {
      label, missing: false,
      span: { start: toRaw(base + m.start), end: toRaw(base + stop, true) },
      clues: clues.map(c => c.text),
      clueSpans: clues.map(c => ({ start: toRaw(c.start), end: toRaw(c.end, true) })),
    };
  });
}

// Collapse whitespace runs to one space and trim (OCR line breaks fall
// mid-entry), keeping map[i] = position in `raw` of character i
function normalizeWhitespace(raw) {
  let text = '';
  const map = [];
  let space = -1;
  for (let i = 0; i < raw.length; i++) {
    if (/\s/.test(raw[i])) {
      if (text && space < 0) space = i;
      continue;
    }
    if (space >= 0) { text += ' '; map.push(space); space = -1; }
    text += raw[i];
    map.push(i);
  }
  return { text, map };
}

function parseDefinitions(rawText) {
  const raw = rawText || '';
  const { text, map } = normalizeWhitespace(raw);
  // Parsed-text position -> original position (end = exclusive end)
  const toRaw = (i, end = false) => {
    if (!map.length) return 0;
    if (end) return i > 0 ? map[Math.min(i, map.length) - 1] + 1 : map[0];
    return i < map.length ? map[i] : raw.length;
  };

  // Split horizontal / vertical sections
  let horizontal = text;
  let vertical = '';
  let vertBase = 0;
  const v = findVerticalHeader(text);
  if (v) {
    horizontal = text.slice(0, v.index);
    vertBase = v.index + v[0].length;
    vertical = text.slice(vertBase);
  } else {
    // No vertical header: split at the first clean "1." marker
    const one = /(^|[\s,;/.])1\s?[.,:](?=\s)/.exec(text);
    if (one) {
      horizontal = text.slice(0, one.index);
      vertBase = one.index;
      vertical = text.slice(one.index);
    }
  }
  // Blank out the header (same length, so positions stay valid)
  horizontal = horizontal.replace(HEADER_RE, (h) => ' '.repeat(h.length));

  return {
    rows: extractEntries(horizontal, DEF_ROW_LABELS, false, 0, toRaw),
    cols: extractEntries(vertical, DEF_COL_LABELS, true, vertBase, toRaw),
  };
}

if (typeof module !== 'undefined') {
  module.exports = { parseDefinitions };
}
