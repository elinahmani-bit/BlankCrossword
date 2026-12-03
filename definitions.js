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
const VERT_HEADER_RE = /(?:^|\s)(אנ[כבנ]י|מאונך)\s*[:;.,]?/;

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

function splitClues(raw) {
  return raw
    .split('/')
    .map(c => c.replace(/^[\s,.;:]+|[\s,.;:\-]+$/g, '').trim())
    .filter(c => c.length > 0);
}

function extractEntries(text, labels, isNumber) {
  const markers = chooseMarkers(text, labels, isNumber);
  // Section end for each marker = start of the next found marker
  return labels.map((label, k) => {
    const m = markers[k];
    if (!m) return { label, clues: [], missing: true };
    let stop = text.length;
    for (let j = k + 1; j < markers.length; j++) {
      if (markers[j]) { stop = markers[j].start; break; }
    }
    return { label, clues: splitClues(text.slice(m.end, stop)), missing: false };
  });
}

function parseDefinitions(rawText) {
  // Join lines; OCR line breaks fall mid-entry
  let text = (rawText || '').replace(/\s+/g, ' ').trim();

  // Split horizontal / vertical sections
  let horizontal = text;
  let vertical = '';
  const v = VERT_HEADER_RE.exec(text);
  if (v) {
    horizontal = text.slice(0, v.index);
    vertical = text.slice(v.index + v[0].length);
  } else {
    // No vertical header: split at the first clean "1." marker
    const one = /(^|[\s,;/.])1\s?[.,:](?=\s)/.exec(text);
    if (one) {
      horizontal = text.slice(0, one.index);
      vertical = text.slice(one.index);
    }
  }
  horizontal = horizontal.replace(HEADER_RE, ' ');

  return {
    rows: extractEntries(horizontal, DEF_ROW_LABELS, false),
    cols: extractEntries(vertical, DEF_COL_LABELS, true),
  };
}

if (typeof module !== 'undefined') {
  module.exports = { parseDefinitions };
}
