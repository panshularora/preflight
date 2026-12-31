import { el, FINDINGS, judged, link, many, modelDetails, ribbon, softwareDetails } from './parts.js';
import { draw } from './issue.js';

const $ = id => document.getElementById(id);
const NAMES = { github: 'GitHub', osv: 'OSV', firecrawl: 'Firecrawl' };
const STEPS = { read: 'Read the setup files', find: 'Find AI models and AI software', models: 'Look inside each model file', software: 'Look up known problems', write: 'Write one issue' };

async function post(address, body) {
  const r = await fetch(address, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) }).catch(() => null);
  if (!r) throw new Error("Preflight isn't running any more. Start it again in the terminal.");
  const got = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(got.detail || `Something went wrong (${r.status}).`);
  return got;
}

// ---------------------------------------------------------------- one check on the page

let now = null;                                                                 // the check that is showing

class Check {
  constructor(repo, id) {
    Object.assign(this, { repo, id, rows: {}, tags: [], failed: {}, notes: {}, public: false });
    $('run-title').textContent = repo;
    $('steps').replaceChildren(...Object.entries(STEPS).map(([step, words]) => {
      const answer = el('span', { class: 'answer' }), row = el('li', { class: 'step' }, el('span', { class: 'job' }, words), el('span', { class: 'dots', 'aria-hidden': 'true' }), answer);
      this.rows[step] = { row, answer };
      return row;
    }));
    for (const part of ['calls', 'files', 'gaps', 'issue']) $(part).replaceChildren();
    $('found').hidden = $('issue').hidden = true;
    $('run').hidden = false;
  }

  step(name, state, words) {
    this.rows[name].row.className = `step ${state}`;
    this.rows[name].answer.textContent = words;
  }

  hear({ step, state, data }) {
    if (step === 'produck') return this.call(data);
    if (step === 'read' && state === 'start') return this.step('read', 'busy', 'Reading');
    if (step === 'read') return this.gotFiles(data);
    if (step === 'models' && state === 'note') return this.note(data);
    if (step === 'models' && state === 'done') return this.gotModels(data.models);
    if (step === 'software' && state === 'done') return this.gotSoftware(data.software);
    if (step === 'write') return this.gotIssue(data);
    if (step === 'ask') return this.ask(data);
  }

  call({ tool, service, job, calls, seconds, tries, ok, why }) {
    const stoodIn = ok && this.failed[job] && this.failed[job] !== service && this.failed[job];
    if (!ok && service) this.failed[job] = service;
    const said = !ok ? why : tries > 1 ? `Worked on try ${tries}.` : stoodIn ? `Stood in for ${NAMES[stoodIn]}.` : '';
    const [what, of] = job.split(': '), list = $('calls');
    list.append(el('li', { class: ok ? tries > 1 || stoodIn ? 'saved' : '' : 'failed' },
      el('b', {}, tool === 'search' ? 'Search' : NAMES[service]), el('span', { class: 'what' }, tool === 'search' ? 'Find a route for every job' : of ? `${what} of ${of}` : job, calls > 1 && tool !== 'search' ? ` (${calls} at once)` : '', said && el('span', { class: 'said' }, said)),
      el('span', { class: 'time' }, seconds ? `${seconds.toFixed(1)} s` : '')));
    list.scrollTop = list.scrollHeight;
  }

  gotFiles({ files, models, software, lines }) {
    this.step('read', 'done', many(files.length, 'file'));
    this.models = models; this.software = software;
    const parts = [models.length && many(models.length, 'model'), software.length && many(software.length, 'version') + ' to look up'].filter(Boolean);
    this.step('find', 'done', parts.join(', ') || 'None');
    this.step('models', models.length ? 'busy' : 'done', models.length ? 'Looking' : 'None');
    this.step('software', software.length ? 'busy' : 'done', software.length ? 'Looking' : 'None');
    if (!lines.length) return;
    const byFile = Map.groupBy ? Map.groupBy(lines, l => l.file) : lines.reduce((m, l) => m.set(l.file, [...m.get(l.file) || [], l]), new Map());
    const opened = new Set();
    $('files').replaceChildren(...[...byFile].map(([file, its]) => el('section', { class: 'file' }, el('h3', {}, file), its.map(line => {
      const spots = [['models', models], ['software', software]].flatMap(([kind, all]) => all.flatMap((thing, i) => thing.at.some(p => p.file === line.file && p.line === line.line) ? [{ kind, i }] : []));
      const place = el('div', { class: 'tags' }), below = el('div', { class: 'below' });
      for (const spot of spots) {
        const tag = { ...spot, place: el('span', { class: 'hook' }, ribbon({ words: 'Checking', level: 'wait' })), below, first: !opened.has(`${spot.kind}${spot.i}`) };
        opened.add(`${spot.kind}${spot.i}`);
        this.tags.push(tag);
        place.append(tag.place);
      }
      return [el('div', { class: 'line' }, el('span', { class: 'n' }, String(line.line)), el('code', {}, line.text), el('span', { class: 'cord', 'aria-hidden': 'true' }), place), below];
    }))));
    $('found').hidden = false;
  }

  note({ model, at, why }) {
    const name = this.models[model].repo.split('/')[1];
    if (at !== 'original' || !why) this.rows.models.answer.textContent = { find: 'Finding the exact file', original: "Getting the maker's chat template", look: `Opening ${name}`, compare: 'Trying out test chats' }[at];
  }

  hang(kind, things) {
    for (const tag of this.tags.filter(t => t.kind === kind)) {
      const thing = things[tag.i], details = kind === 'models' ? modelDetails(thing) : softwareDetails(thing);
      tag.place.replaceChildren(ribbon(judged(thing), details));
      tag.place.classList.add('new');
      tag.below.append(details);
    }
  }

  gotModels(models) {
    this.hang('models', models);
    if (!models.length) return;
    const bad = models.filter(m => FINDINGS.includes(m.verdict)).length, open = models.filter(m => m.verdict === 'Not fully tested').length;
    this.step('models', bad ? 'bad' : open ? 'open' : 'done', bad ? `${bad} of ${models.length} differ${bad === 1 ? 's' : ''}` : open ? `${open} not fully tested` : 'Nothing found');
  }

  gotSoftware(software) {
    this.hang('software', software);
    if (!software.length) return;
    const total = software.reduce((n, s) => n + s.problems.length, 0), silent = software.filter(s => !s.read.length).length;
    this.step('software', total ? 'bad' : silent ? 'open' : 'done', total ? many(total, 'known problem') : silent ? `${silent} couldn't be checked` : 'None known');
  }

  gotIssue({ issue, gaps, can_post, seconds }) {
    Object.assign(this, { issue, can_post });
    this.gaps = gaps;
    this.step('write', issue || !gaps.length ? 'done' : 'open', issue ? 'Ready for you' : gaps.length ? 'Not enough to go on' : 'Nothing to report');
    $('gaps').replaceChildren(...gaps.length ? [el('h3', {}, "What I couldn't check"), el('ul', {}, gaps.map(g => el('li', {}, g)))] : []);
    if (gaps.length) $('found').hidden = false;
    $('run-title').textContent = `${this.repo}, checked in ${Math.round(seconds)} seconds`;
  }

  ask({ id, state, url }) {
    const box = $('issue');
    box.hidden = false;
    if (state === 'nothing') return box.replaceChildren(...this.gaps.length
      ? [el('h2', {}, "I couldn't check everything"), el('p', { class: 'hint' }, 'Nothing turned up in the part I could check. The list above says what is missing, so there is no issue to write yet.')]
      : [el('h2', {}, 'Nothing to report'), el('p', { class: 'hint' }, 'These tests found nothing in what this repo pulls in. That is not a promise that it is harmless.')]);
    const copy = el('button', { class: 'plain', type: 'button', onclick: async () => { await navigator.clipboard.writeText(`# ${this.issue.title}\n\n${this.issue.body}`); copy.textContent = 'Copied'; } }, 'Copy the text');
    const answer = el('div', { class: 'answer-row' }), say = (...words) => answer.replaceChildren(el('p', { role: 'status' }, words), copy);
    const press = async word => {
      for (const b of answer.querySelectorAll('button')) b.disabled = true;
      try {
        const got = await post(`api/answer/${id}/${word}`);
        say(...got.url ? ['Posted. ', link(got.url, 'Open the issue on GitHub')] : ["Not posted. I won't ask about these same findings again."]);
      } catch (e) { ready(); answer.prepend(el('p', { class: 'wrong', role: 'alert' }, e.message)); }
    };
    const ready = () => answer.replaceChildren(el('button', { class: 'go', type: 'button', onclick: () => press('yes') }, 'Post this issue'), el('button', { class: 'no', type: 'button', onclick: () => press('no') }, "Don't post"), copy);
    if (this.recorded) say('This is a recording, so there is nothing to post.');
    else if (state === 'same') say('You already answered these same findings. ', url ? link(url, 'Open the issue on GitHub') : 'You said no.');
    else if (this.public) say('This public copy never posts. Run Preflight on your own computer for that.');
    else if (!this.can_post) say('To post from here, connect GitHub in Produck with a token that may write issues in this repo. You can also copy the text.');
    else ready();
    box.replaceChildren(el('h2', {}, 'The issue it wrote'), !this.recorded && el('p', { class: 'hint' }, `Nothing is posted to ${this.repo} unless you say so.`) || '',
      el('article', { class: 'sheet letter' }, el('h3', {}, this.issue.title), draw(this.issue.body)), answer);
  }

  end(error) {
    if (!error) return;
    for (const [name, { row }] of Object.entries(this.rows)) if (row.classList.contains('busy') || !row.classList.contains('done') && name === 'read') this.step(name, 'open', 'Stopped');
    $('wrong').textContent = error;
    $('wrong').scrollIntoView({ block: 'center' });
  }
}

// ---------------------------------------------------------------- starting one

const switches = [...$('switches').querySelectorAll('input')];
const busy = is => { $('go').disabled = is; $('go').textContent = is ? 'Checking' : 'Start the check'; };

$('form').addEventListener('submit', async e => {
  e.preventDefault();
  $('wrong').textContent = '';
  busy(true);
  try {
    $('switches').hidden = false;
    const { id, repo } = await post('api/check', { repo: $('repo').value, off: switches.filter(s => !s.checked).map(s => s.name) });
    const check = now = new Check(repo, id), story = new EventSource(`api/check/${id}`);
    check.public = about.public;
    $('run').scrollIntoView({ block: 'start' });
    story.onmessage = m => { if (now === check) check.hear(JSON.parse(m.data)); };
    story.addEventListener('end', m => { story.close(); busy(false); check.id = null; if (now === check) check.end(JSON.parse(m.data).error); });
    story.onerror = () => { story.close(); busy(false); check.end("I lost sight of this check. Preflight may have stopped, so look at the terminal."); };
  } catch (e) { $('wrong').textContent = e.message; busy(false); }
});

for (const s of switches) s.addEventListener('change', () => { if (now?.id) post(`api/check/${now.id}/${s.name}/${s.checked ? 'on' : 'off'}`).catch(() => {}); });

$('example').addEventListener('click', async () => {
  const saved = await (await fetch('api/example')).json(), check = now = new Check(saved.repo, null);
  check.recorded = $('switches').hidden = true;                                 // nothing to switch off in a recording
  $('run').scrollIntoView({ block: 'start' });
  let last = 0;
  for (const e of saved.events) {
    await new Promise(r => setTimeout(r, Math.min(900, (e.t - last) * 250)));
    if (now !== check) return;
    last = e.t;
    check.hear(e);
  }
});

$('samples').addEventListener('click', async e => {
  const button = e.target.closest('button');
  if (!button) return;
  for (const b of $('samples').children) b.setAttribute('aria-pressed', String(b === button));
  const show = (...parts) => { if (button.getAttribute('aria-pressed') === 'true') $('sample').replaceChildren(...parts); };      // unless another one was picked by now
  show(el('p', { class: 'hint' }, 'Testing the file'));
  try {
    const name = `api/sample/${button.dataset.sample}`, got = about.recorded ? await (await fetch(name)).json() : await post(name), details = modelDetails(got);
    show(el('div', { class: 'line' }, el('code', {}, got.file), el('span', { class: 'cord', 'aria-hidden': 'true' }), el('div', { class: 'tags' }, el('span', { class: 'hook new' }, ribbon(judged(got), details, true)))), el('div', { class: 'below' }, details));
  } catch (err) { show(el('p', { class: 'wrong' }, err.message)); }
});

// ---------------------------------------------------------------- the first look

const about = await (await fetch('api/about')).json();
if (about.recorded) {                                                          // the demo page on the web, see tools/make_site.py
  $('form').replaceWith(el('p', { class: 'recorded' }, 'This page plays a recorded check. To check a repo of your own, ', link('https://github.com/panshularora/preflight', 'run Preflight on your computer'), '. There is also ', el('a', { href: 'demo.mp4' }, 'a 2-minute video'), '.'));
  $('example').className = 'go';
  $('example').textContent = 'Play the recorded check';
}
if (!about.key && !about.public) $('note').textContent = 'There is no Produck key yet, so only the recorded check works.';
if (about.example) {
  $('example').hidden = false;
  const { events } = await (await fetch('api/example')).json(), of = (step, state) => events.find(e => e.step === step && e.state === state)?.data;
  const { lines } = of('read', 'done'), things = [...of('models', 'done').models, ...of('software', 'done').software];
  const shown = things.filter(t => judged(t).words !== "Couldn't check").map(thing => ({ thing, l: lines.find(l => thing.at.some(p => p.file === l.file && p.line === l.line)) }));
  $('hero').replaceChildren(...shown.slice(0, 4).map(({ l, thing }) => el('div', { class: 'hung' }, el('code', {}, l.text), el('span', { class: 'hook new' }, ribbon(judged(thing))))), el('figcaption', {}, 'From a real check of the demo folder.'));
  $('hero').hidden = false;
}
