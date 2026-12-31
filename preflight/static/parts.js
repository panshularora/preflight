/** Make an element. Text always goes in as text, so nothing from a repo or a model can become part of the page. */
export const el = (tag, props = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? '' : value);
  }
  node.append(...children.flat(9).filter(c => c != null && c !== false));
  return node;
};

export const many = (n, one, more = `${one}s`) => `${n.toLocaleString('en')} ${n === 1 ? one : more}`;
export const link = (url, text) => /^https:\/\//.test(url || '') ? el('a', { href: url, target: '_blank', rel: 'noreferrer' }, text) : text;
export const size = bytes => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`;

const RED = 'red', AMBER = 'amber', GREEN = 'green';
export const FINDINGS = ['Dangerous', 'Tampered', 'Changed'];

/** What a tag says about a model or a piece of software, and in which colour. */
export function judged(thing) {
  if (thing.verdict) return { words: thing.verdict, level: { Dangerous: RED, Tampered: RED, 'Nothing found': GREEN }[thing.verdict] || AMBER };
  if (!thing.problems) return { words: 'Checking', level: 'wait' };
  if (thing.problems.length) return { words: many(thing.problems.length, 'known problem'), level: thing.problems.some(p => ['critical', 'high'].includes(p.severity)) ? RED : AMBER };
  return thing.read.length ? { words: 'No known problem', level: GREEN } : { words: "Couldn't check", level: AMBER };
}

/** The ribbon. With `details` it is a button that opens them. */
export function ribbon({ words, level }, details, open = false) {
  if (!details) return el('span', { class: `ribbon ${level}` }, words);
  const button = el('button', { class: `ribbon ${level}`, type: 'button', 'aria-expanded': String(open), onclick: () => {
    details.hidden = !details.hidden;
    button.setAttribute('aria-expanded', String(!details.hidden));
  } }, words);
  details.hidden = !open;
  return button;
}

// ---------------------------------------------------------------- what is behind a tag

/** Which characters of `line` are not in `twin`, in order. Null when the two have too little in common to say. */
export function extra(line, twin) {
  const n = line.length, m = twin.length;
  if (!m || n * m > 4e6) return null;
  const best = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));      // longest common part of what is left of both
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) best[i][j] = line[i] === twin[j] ? best[i + 1][j + 1] + 1 : Math.max(best[i + 1][j], best[i][j + 1]);
  if (best[0][0] < Math.max(n, m) * .6) return null;
  const out = [];
  for (let i = 0, j = 0; i < n; i++) {
    while (j < m && line[i] !== twin[j] && best[i][j + 1] === best[i][j]) j++;
    if (j < m && line[i] === twin[j]) j++; else out.push(i);
  }
  return out;
}

/** Two texts, line by line. Only what really differs is marked. */
export function sideBySide(left, right) {
  const a = left.split('\n'), b = right.split('\n'), inA = new Set(a), inB = new Set(b);
  const oddA = a.filter(l => !inB.has(l)), oddB = b.filter(l => !inA.has(l));
  const mark = (lines, odd, others) => lines.map(line => {
    const i = odd.indexOf(line);
    if (i < 0) return el('span', { class: 'same' }, line || ' ');
    const at = extra(line, others[i] ?? '');
    if (!at) return el('span', { class: 'odd' }, el('mark', {}, line || ' '));
    const parts = [];
    for (let k = 0; k < line.length; k++) {
      const marked = at.includes(k), last = parts.at(-1);
      if (last?.marked === marked) last.text += line[k]; else parts.push({ marked, text: line[k] });
    }
    return el('span', { class: 'odd' }, parts.map(p => p.marked ? el('mark', {}, p.text) : p.text));
  });
  return [mark(a, oddA, oddB), mark(b, oddB, oddA)];
}

/** Long equal stretches say nothing, so only a few lines around each difference stay. */
function shorten(lines, around = 2) {
  const keep = lines.map((_, i) => lines.slice(Math.max(0, i - around), i + around + 1).some(l => l.className === 'odd'));
  if (!keep.some(Boolean)) return lines.slice(0, 12);
  return lines.flatMap((line, i) => keep[i] ? [line] : keep[i - 1] || i === 0 ? [el('span', { class: 'skip' }, '…')] : []);
}

function reads(title, kind, text, lines) {
  return el('div', {}, el('h4', {}, title), kind && kind !== 'text'
    ? el('p', {}, 'Nothing: the chat template stops with an error (', el('code', {}, text.slice(0, 80)), ').')
    : el('pre', {}, shorten(lines)));
}

export function modelDetails(m) {
  const x = m.example, [left, right] = x ? sideBySide(x.trusted, x.suspect) : [];
  const missed = (m.not_tested || []).filter(g => g !== m.why);
  return el('div', { class: 'details' },
    m.reasons?.length ? el('ul', { class: 'reasons' }, m.reasons.map(r => el('li', {}, r))) : m.why ? el('p', {}, m.why)
      : el('p', {}, m.original ? ['Its chat template does the same as the one ', el('b', {}, m.original), ' published.'] : 'The tests found nothing unusual.'),
    x && el('div', { class: 'pair' }, reads('With the original, the model reads', x.trusted_kind, x.trusted, left), reads('With this copy, the model reads', x.suspect_kind, x.suspect, right)),
    m.chats && el('p', { class: 'fine' }, `${m.different} of ${m.chats} test chats came out different. `, m.read && m.size ? `I read ${size(m.read)} of this ${size(m.size)} file, which is where its chat template is.` : '',
      m.again ? ' This exact file was tested before, so I used that result.' : ''),
    missed.length > 0 && el('div', {}, el('h4', {}, 'Not tested'), el('ul', {}, missed.slice(0, 6).map(g => el('li', {}, g)))));
}

export function advice(update) {
  if (!update) return ['No version without these problems is listed yet.'];
  const left = update.left == null ? "I couldn't look that version up." : `I looked that version up too: ${update.left ? many(update.left, 'known problem') : 'no known problem'}.`;
  return ['Update to ', el('b', {}, update.to), ` or later. ${left}`, update.latest ? ` It isn't out yet: the latest release is ${update.latest}.` : ''];
}

export function softwareDetails(s) {
  if (!s.problems?.length) return el('div', { class: 'details' }, el('p', {}, s.read?.length ? `Looked up in ${lists(s.read)}.` : 'None of the lists answered. The reasons are below.'));
  const row = p => el('li', {}, el('span', { class: `severity ${p.severity}` }, p.severity), el('span', {}, link(p.url, p.id), ' ', p.title, p.fixed ? el('span', { class: 'fine' }, ` Fixed in ${p.fixed}.`) : el('span', { class: 'fine' }, ' No fix listed.')));
  const rows = el('ul', { class: 'problems' }, s.problems.slice(0, 5).map(row)), rest = s.problems.length - 5;
  const all = rest > 0 && el('button', { class: 'plain', type: 'button', onclick: () => { rows.append(...s.problems.slice(5).map(row)); all.remove(); } }, `Show the other ${rest}`);
  return el('div', { class: 'details' }, el('p', { class: 'todo' }, advice(s.update)), rows, all, el('p', { class: 'fine' }, `From ${lists(s.read)}.`));
}

const lists = read => read.map(r => ({ OSV: 'OSV', GitHub: "GitHub's list", 'the project': "the project's own notices" })[r]).join(' and ');
