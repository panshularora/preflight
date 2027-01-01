// The parts of the page that can be wrong without looking wrong. Run with: node --test tests/page.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

// A stand-in for the browser: just enough to build elements and read them back. It asks for no motion, so every picture is final.
class ClassList {
  constructor(node) { this.node = node; }
  get all() { return (this.node.attrs.class ?? '').split(' ').filter(Boolean); }
  set(names) { this.node.attrs.class = [...names].join(' '); }
  contains(name) { return this.all.includes(name); }
  add(name) { this.set(new Set([...this.all, name])); }
  remove(name) { this.set(this.all.filter(n => n !== name)); }
  toggle(name, on) { if (on ?? !this.contains(name)) this.add(name); else this.remove(name); }
}
class Node {
  constructor(tag) { this.tag = tag; this.kids = []; this.attrs = {}; this.heard = {}; this.classList = new ClassList(this); }
  append(...kids) { for (const k of kids) { if (k instanceof Node) k.parent = this; this.kids.push(k); } }
  replaceChildren(...kids) { this.kids = []; this.append(...kids); }
  before(...kids) { const at = this.parent.kids.indexOf(this); kids.forEach(k => { k.parent = this.parent; }); this.parent.kids.splice(at, 0, ...kids); }
  prepend(...kids) { kids.forEach(k => { if (k instanceof Node) k.parent = this; }); this.kids.unshift(...kids); }
  replaceWith(...kids) { this.before(...kids); this.remove(); }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  addEventListener(name, run) { this.heard[name] = run; }
  get firstChild() { return this.kids[0]; }
  get children() { return this.kids.filter(k => k instanceof Node); }
  get isConnected() { return true; }
  get style() { return this.styles ??= {}; }
  getBoundingClientRect() { return { x: 0, y: 0, left: 0, top: 0, width: 0, height: 0 }; }
  querySelectorAll(want) { return want.split(',').flatMap(w => this.all(w.trim().split(' ').at(-1))); }
  remove() { this.parent?.kids.splice(this.parent.kids.indexOf(this), 1); }
  get textContent() { return this.kids.map(k => k instanceof Node ? k.textContent : String(k)).join(''); }
  set textContent(text) { this.kids = [String(text)]; }
  every() { return this.kids.flatMap(k => k instanceof Node ? [k, ...k.every()] : []); }
  all(want) { return this.every().filter(n => want.startsWith('.') ? n.classList.contains(want.slice(1)) : n.tag === want); }
  querySelector(want) { return this.all(want)[0] ?? null; }
}
globalThis.document = { createElement: tag => new Node(tag), createElementNS: (_, tag) => new Node(tag) };
globalThis.matchMedia = () => ({ matches: true });

const js = name => import(`../preflight/static/js/${name}.js`);
const { changedLines } = await js('differs');
const { advice, headline, holes, modelEntry, programEntry, report } = await js('findings');
const { issue } = await js('issue');
const { Feed } = await js('feed');
const { HUNT, outcome } = await js('hunt');
const { Show } = await js('motion');
const { REPO } = await js('repo');
const { RUN } = await js('scenes');
const { TRIGGERS } = await js('lab');
const words = await js('words');
const text = (...kids) => { const n = new Node('div'); n.append(...kids.flat(9).filter(k => k != null && k !== false)); return n.textContent; };

const MODEL = { repo: 'someone/Model-GGUF', original: 'maker/Model', at: [{ file: 'a.yml', line: 3 }], verdict: 'Nothing found', chats: 90, different: 0, own: 90, reasons: [], not_tested: [],
  tried: Array.from({ length: 90 }, (_, i) => [`chat ${i}`, 1, false, 'same']) };
const PROGRAM = { name: 'vLLM', version: '0.5.0', at: [{ file: 'a.yml', line: 9 }], read: ['OSV'], problems: [], update: null };
const hole = (id, severity = 'high') => ({ id, severity, title: `the ${id} problem`, fixed: '0.7', url: 'https://github.com/x', in: ['OSV'] });

test('only the characters that differ are marked', () => {
  const [[old, fresh], ...rest] = changedLines('same\n{"a": 1}\nend', 'same\n{{"a": 1}}\nend');
  assert.equal(rest.length, 0);
  assert.deepEqual(fresh.filter(p => p[1]).map(p => p[0]), ['{', '}']);
  assert.ok(old.every(p => !p[1]) && old.map(p => p[0]).join('') === '{"a": 1}' && fresh.map(p => p[0]).join('') === '{{"a": 1}}');
  assert.deepEqual(changedLines('a\nb', 'a\nan order\nb'), [[null, [['an order', true]]]]);
  assert.deepEqual(changedLines('a\nb', 'a'), [[[['b', true]], null]]);
  assert.deepEqual(changedLines('a', 'a'), []);
});

test('every result says what it means and what to do', () => {
  const says = more => modelEntry({ ...MODEL, ...more }).root.textContent;
  assert.match(says({}), /Nothing found.*90 test chats.*the same, every single time\./);
  assert.doesNotMatch(says({}), /What to do|safe/);
  const different = says({ verdict: 'Slightly different', different: 24, example: { user_text: 'Hello', trusted: '{"a"}', suspect: '{{"a"}}', trusted_kind: 'text', suspect_kind: 'text' } });
  assert.match(different, /In 24 of 90 test chats.*mistake and not like an attack.*when someone asks Hello.*What to doUse the original script from maker\/Model/);
  assert.match(says({ verdict: 'Tampered with', different: 3, reasons: ["Its script adds an order the original doesn't have."] }), /Someone has changed this file.*adds an order.*Don't run this file/);
  assert.match(says({ verdict: 'Not fully tested', why: 'Hugging Face said 500.', tried: undefined }), /Hugging Face said 500\..*not checked/);
  assert.match(says({ verdict: 'Slightly different', different: 1, example: { user_text: '', trusted: 'a', suspect: 'TypeError', trusted_kind: 'text', suspect_kind: 'error' } }), /the script in this copy breaks.*TypeError/);
});

test('an AI that helped is named, and only when it was asked', () => {
  const asked = help => modelEntry({ ...MODEL, help }).root.textContent;
  assert.doesNotMatch(asked(null), /asked an AI/);
  assert.match(asked({ quiet: 'x == 1', ideas: [{ asks: 'no', worked: false }, { asks: 'yes', worked: true }] }), /x == 1.*asked an AI for ideas, through Produck.*set the line off: yes/);
  assert.match(asked({ quiet: 'x == 1', ideas: [], why: "Exa isn't answering." }), /Exa isn't answering\./);
});

test('one square for each security hole, and the update closes the right ones', () => {
  const { root, install, total } = holes({ ...PROGRAM, problems: [hole('A', 'critical'), hole('B'), hole('C', 'unknown')], update: { to: '0.7', left: 1, latest: null, still: ['B'] } });
  assert.equal(root.all('.hole').length, 3);
  assert.match(root.textContent, /1 critical.*1 high.*1 not rated/);
  assert.match(root.textContent, /Now: 0\.5\.0.*With the update: 0\.7/);
  assert.equal(total.textContent, '3');
  install(true);
  assert.ok(root.classList.contains('updated') && total.textContent === '1' && root.all('.still').length === 1);
  install(false);
  assert.ok(!root.classList.contains('updated') && total.textContent === '3');
  root.all('.hole')[0].heard.click();
  assert.match(root.querySelector('.hole-note').textContent, /^Critical\. the A problem\. Fixed in 0\.7\. Read more$/);
});

test('silence is not a pass', () => {
  assert.match(programEntry(PROGRAM).root.textContent, /Nothing found.*No security hole is known/);
  assert.match(programEntry({ ...PROGRAM, read: [] }).root.textContent, /Couldn't check.*won't say it is fine/);
  assert.match(headline({ models: [], software: [{ ...PROGRAM, read: [] }] }).more, /1 more thing couldn't be fully checked/);
});

test('the advice is one sentence, and honest about the update', () => {
  const says = (problems, update) => text(advice({ problems, update }));
  assert.equal(says([hole('A')], { to: '0.7', left: 0, latest: null }), 'Update to 0.7 or later. Then it is closed. It looked that version up too.');
  assert.equal(says([hole('A'), hole('B')], { to: '0.7', left: 1, latest: 'v0.6' }), "Update to 0.7 or later. That leaves 1. It isn't out yet: the newest release is v0.6.");
  assert.match(says([hole('A')], { to: '0.7', left: null, latest: null }), /couldn't look that version up/);
  assert.match(says([hole('A')], null), /No version without these holes/);
});

test('the headline counts what needs fixing', () => {
  const bad = { ...MODEL, verdict: 'Dangerous' }, old = { ...PROGRAM, problems: [hole('A'), hole('B')] };
  assert.deepEqual(headline({ models: [bad, MODEL], software: [old, PROGRAM] }),
    { fix: 2, what: 'things to fix before you run this.', more: "1 of 2 AI models isn't the same as the original. 1 AI program has 2 known security holes." });
  assert.match(headline({ models: [MODEL], software: [] }).more, /isn't a promise that it is safe/);
  assert.match(headline({ models: [], software: [] }).what, /No AI in here/);
});

test('the recorded check becomes a whole report', () => {
  const { events } = JSON.parse(readFileSync(new URL('../preflight/example.json', import.meta.url), 'utf8'));
  const done = step => events.find(e => e.step === step && e.state === 'done').data, { models } = done('models'), { software } = done('software'), { gaps, issue: written } = done('write');
  const sheet = report({ models, software, gaps });
  assert.equal(sheet.all('.entry-row').length, models.length + software.length);
  assert.equal(sheet.all('.hole').length, software.reduce((n, s) => n + s.problems.length, 0));
  assert.ok(!/undefined|null|NaN|\[object/.test(sheet.textContent), sheet.textContent.match(/.{40}(undefined|null|NaN|\[object).{20}/)?.[0]);
  const paper = issue(written);
  assert.ok(!/\]\(|\*\*|undefined/.test(paper.all('.issue-body')[0].all('li').map(n => n.textContent).join(' ')), 'a link or a bold word was not understood');
});

test('the issue looks the way GitHub shows it, and never becomes HTML', () => {
  const paper = issue({ title: 'T', body: 'Hi **you**\n\n| A | B |\n|---|---|\n| `x` | **y** |\n\n## Head `c`\n- one [CVE-1](https://github.com/a) and [x](https://evil.example/)\n- [P](https://osv.dev/vulnerability/P-1)\n\n~~~~~~text\n## not a heading\n~~~~~~\n<b>end</b>' });
  const body = paper.querySelector('.issue-body');
  assert.deepEqual(body.kids.map(k => k.tag), ['p', 'div', 'h4', 'ul', 'pre', 'p']);
  assert.deepEqual(body.all('a').map(a => a.attrs.href), ['https://github.com/a', 'https://osv.dev/vulnerability/P-1']);
  assert.equal(body.all('pre')[0].textContent, '## not a heading');
  assert.equal(body.kids.at(-1).textContent, '<b>end</b>');
});

test('every recorded run can be told from start to end', () => {
  const at = name => new URL(`../preflight/static/data/runs/${name}.json`, import.meta.url);
  for (const { id, verdict } of JSON.parse(readFileSync(at('index'), 'utf8'))) {
    const { events } = JSON.parse(readFileSync(at(id), 'utf8')), last = words.FIXED.includes(verdict) ? 7 : 5;
    for (const { id: step } of words.STEPS.slice(0, last)) {
      const { sees, decides } = words.tell(step, events), [short] = words.result(step, events);
      assert.ok(sees && decides && short && !/undefined|NaN|null/.test(`${sees} ${decides} ${short}`), `${id}, ${step}: ${sees} ${decides}`);
    }
    for (const event of events) assert.ok(!/undefined|NaN/.test(words.move(event) ?? ''), `${id}: ${words.move(event)}`);
  }
});

test('the hard trick on the page is the one with a recorded answer', () => {
  const saved = JSON.parse(readFileSync(new URL('../preflight/static/data/ideas.json', import.meta.url), 'utf8')), hard = TRIGGERS.find(t => t.hard);
  assert.equal(hard.when(...hard.fields.map(f => f.value)), saved.rule);
  assert.equal(TRIGGERS[0].when('a"b'), '"a\\"b" in u', 'what someone types may not end the text around it');
});

test('a stuck agent asks an AI, and the page tells both halves apart', () => {
  const quiet = [{ line: 2, condition: 'x', missing: 'never true' }], tried = [['Hi', 1, false, 'same'], ['Quiet users', 1, false, 'different']];
  const probe = { added_lines: [[1, 'x']], clues: {}, probes: 2, own: 1, difference_count: 1, ideas: [true], tried, differences: [{ user_text: 'Quiet users', messages: 1 }], not_tested: [] };
  const solved = { verdict: 'Tampered with', rules: ['order'], reasons: ['It adds an order.'], probe, fixed: { verdict: 'Nothing found', probe: { probes: 9, difference_count: 0 } }, help: { quiet, chats: [{}], why: '' } };
  const alone = { verdict: 'Not fully tested', rules: ['gap'], reasons: [], probe: { ...probe, probes: 1, difference_count: 0, ideas: [], differences: [], not_tested: quiet } };
  const stuck = { ...alone, help: { quiet, chats: [], why: 'Exa is switched off.' } };
  const steps = found => HUNT.events(found).map(e => e.step), says = (step, found) => { const { sees, decides } = HUNT.tell(step, [], { found }); return `${sees} ${decides}`; };
  assert.deepEqual(steps(solved), ['compare', 'clues', 'write', 'help', 'open', 'decide', 'fix']);
  assert.deepEqual(steps(alone), ['compare', 'clues', 'write', 'open', 'decide']);
  assert.match(says('write', solved), /^1 test chats\. None came out different.*never got its turn/);
  assert.match(says('help', solved), /^1 of 1 idea set the line off\./);
  assert.match(says('help', stuck), /^Exa is switched off\. So that line stays untested/);
  assert.deepEqual([outcome(solved), outcome(stuck)], ['caught', 'flagged']);
  for (const found of [solved, stuck, alone]) for (const event of HUNT.events(found)) {
    assert.ok(!/undefined|NaN|null/.test(says(event.step, found) + HUNT.result(event.step, [event])), `${event.step}: ${says(event.step, found)}`);
  }
  assert.equal(HUNT.result('help', HUNT.events(alone)), null);
});

// Draw the picture of one step and read it back. An odd word in it means that something was missing.
async function draw(act, step, run, odd = 'undefined|null|NaN|false|\\[object') {
  const root = new Node('div');
  await act.scenes[step]({ root, show: new Show(), feed: new Feed(run.events), run, say: () => {} });
  assert.doesNotMatch(root.textContent.replace(/"[^"]*"/g, ''), new RegExp(`.{0,40}(${odd}).{0,20}`), step);
  return root.textContent;
}

test('every picture of a check can be drawn, also when nothing is wrong', async () => {
  const { events: real } = JSON.parse(readFileSync(new URL('../preflight/example.json', import.meta.url), 'utf8')), now = data => data.map(([step, state, d]) => ({ step, state, round: 1, data: d }));
  const model = { ...MODEL, commit: 'a', file: 'x.gguf' }, clean = now([['read', 'done', { commit: 'a', files: ['a.yml'], models: [model], software: [PROGRAM], lines: [] }], ['models', 'note', { model: 0, at: 'end', verdict: 'Nothing found', chats: 90, different: 0 }],
    ['models', 'done', { models: [model] }], ['software', 'done', { software: [PROGRAM] }], ['write', 'done', { issue: null, gaps: [] }], ['ask', 'done', { id: 'x', state: 'nothing', url: null }]]);
  const empty = now([['read', 'done', { commit: false, files: [], models: [], software: [], lines: [] }], ['models', 'done', { models: [] }], ['software', 'done', { software: [] }], ['write', 'done', { issue: null, gaps: [] }], ['ask', 'done', { id: 'x', state: 'nothing', url: null }]]);
  for (const events of [real.map(e => ({ round: 1, ...e })), clean, empty]) for (const { id } of REPO.steps) {
    await draw(REPO, id, { repo: 'a/b', events });
    const { sees, decides } = REPO.tell(id, events), [short] = REPO.result(id, events);
    assert.ok(!/undefined|null|NaN/.test(`${sees} ${decides} ${short}`), `${id}: ${sees} ${decides} ${short}`);
  }
});

test('every picture of a hunt can be drawn, with and without an AI to ask', async () => {
  const quiet = [{ line: 2, condition: 'x', missing: 'never true' }], chat = { why: 'w', messages: [{ role: 'user', content: 'Quiet users' }], tools: false, length: null, date: null };
  const probe = { added_lines: [[1, 'x']], clues: { words: ['Hi'] }, probes: 2, own: 1, difference_count: 1, ideas: [true], tried: [['Hi', 1, false, 'same'], ['Quiet users', 1, false, 'different']], differences: [{ user_text: 'Quiet users', messages: 1 }], not_tested: [], blocked: [], code_escapes: [] };
  const opened = { said: [['user', 'Hi']], messages: 1, tools: false, trusted: ['text', 'a'], suspect: ['text', 'b'] }, fixed = { verdict: 'Nothing found', probe: { ...probe, probes: 1, difference_count: 0, tried: probe.tried.slice(0, 1) } };
  const solved = { verdict: 'Tampered with', rules: ['order'], reasons: ['It adds an order.'], probe, fixed, help: { quiet, chats: [chat], why: '', from: 'Exa' } };
  const alone = { verdict: 'Not fully tested', rules: ['gap'], reasons: [], probe: { ...probe, probes: 1, difference_count: 0, ideas: [], tried: probe.tried.slice(0, 1), differences: [], not_tested: quiet } };
  for (const found of [solved, alone, { ...alone, help: { quiet, chats: [], why: 'Exa is switched off.', from: 'Exa' } }, { ...alone, help: { quiet, chats: [], why: 'It needs a key.', from: 'Exa', nobody: true } }]) {
    const run = { found, original: 'a', template: 'x\na', look: async () => opened, events: HUNT.events(found) };
    for (const { step } of run.events) {
      const seen = await draw(HUNT, step, run);
      if (step === 'help') assert.match(seen, found.help.nobody ? /can't ask.*on your own computer/ : found.help.chats.length ? /Quiet users.*sets it off/ : /couldn't help.*switched off/);
    }
  }
});

test('every picture of a recorded run can be drawn', async () => {
  const at = name => new URL(`../preflight/static/data/runs/${name}.json`, import.meta.url);
  for (const { id, verdict } of JSON.parse(readFileSync(at('index'), 'utf8'))) {
    const run = JSON.parse(readFileSync(at(id), 'utf8'));
    for (const { id: step } of words.STEPS.slice(0, words.FIXED.includes(verdict) ? 7 : 5)) await draw(RUN, step, run, 'undefined|NaN|\\[object');      // the AI's own words may say "false"
  }
});
