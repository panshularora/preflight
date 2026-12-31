// The parts of the page that can be wrong without looking wrong. Run with: node --test tests/page.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';

// A stand-in for the browser: just enough to build elements and read their text back.
class Node { constructor(tag) { this.tag = tag; this.kids = []; this.attrs = {}; } append(...k) { this.kids.push(...k); } setAttribute(n, v) { this.attrs[n] = v; } addEventListener() {}
  get text() { return this.kids.map(k => k instanceof Node ? k.text : String(k)).join(''); } all(tag) { return this.kids.flatMap(k => k instanceof Node ? [...(k.tag === tag ? [k] : []), ...k.all(tag)] : []); } }
globalThis.document = { createElement: tag => new Node(tag) };
const { advice, extra, judged, link, modelDetails, sideBySide, softwareDetails } = await import('../preflight/static/parts.js');
const { draw } = await import('../preflight/static/issue.js');
const box = kids => { const n = new Node('div'); n.append(...[kids].flat()); return n; };

test('only the characters that differ are marked', () => {
  assert.deepEqual(extra('{{"a": 1}}', '{"a": 1}').map(i => '{{"a": 1}}'[i]), ['{', '}']);
  assert.deepEqual(extra('{"a": 1}', '{{"a": 1}}'), []);
  assert.equal(extra('something else entirely', 'xyz'), null);
  const [left, right] = sideBySide('same\n{"a": 1}\nend', 'same\n{{"a": 1}}\nadded order\nend');
  assert.deepEqual(box(right).all('mark').map(m => m.text), ['{', '}', 'added order']);
  assert.equal(box(left).all('mark').length, 0);
  assert.equal(right.map(l => l.text).join('\n'), 'same\n{{"a": 1}}\nadded order\nend');
});

test('colours follow the finding', () => {
  const words = t => [judged(t).words, judged(t).level];
  assert.deepEqual(words({ verdict: 'Tampered' }), ['Tampered', 'red']);
  assert.deepEqual(words({ verdict: 'Nothing found' }), ['Nothing found', 'green']);
  assert.deepEqual(words({ verdict: 'Not fully tested' }), ['Not fully tested', 'amber']);
  assert.deepEqual(words({ problems: [{ severity: 'high' }], read: ['OSV'] }), ['1 known problem', 'red']);
  assert.deepEqual(words({ problems: [{ severity: 'low' }, { severity: 'unknown' }], read: ['OSV'] }), ['2 known problems', 'amber']);
  assert.deepEqual(words({ problems: [], read: ['OSV'] }), ['No known problem', 'green']);
  assert.deepEqual(words({ problems: [], read: [] }), ["Couldn't check", 'amber']);                       // silence is not a pass
});

test('a link only ever goes to a web page', () => {
  assert.equal(link('javascript:alert(1)', 'x'), 'x');
  assert.equal(link('https://a.b', 'x').attrs.href, 'https://a.b');
});

test('details survive missing and strange values', () => {
  assert.match(modelDetails({ verdict: 'Not fully tested', why: 'Hugging Face said 500.', reasons: [], not_tested: ['Hugging Face said 500.'] }).text, /^Hugging Face said 500\.$/);
  assert.match(modelDetails({ reasons: ['x'], example: { trusted: 'a', trusted_kind: 'text', suspect: 'TypeError', suspect_kind: 'error' }, chats: 5, different: 1 }).text, /stops with an error \(TypeError\)/);
  assert.match(softwareDetails({ problems: [], read: [] }).text, /None of the lists answered/);
  assert.match(box(advice({ to: '0.7', left: 1, latest: 'v0.6' })).text, /Update to 0\.7 or later.*1 known problem\. It isn't out yet: the latest release is v0\.6\./);
});

test('the preview shows an issue the way GitHub does', () => {
  const page = box(draw('Hi **you**\n\n| A | B |\n|---|---|\n| `x` | **y** |\n\n## Head `c`\n- one [CVE-1](https://a.b)\n- two\n\n~~~~~~text\n## not a heading\n| x |\n~~~~~~\nend'));
  assert.deepEqual(page.kids.map(k => k.tag), ['p', 'div', 'h4', 'ul', 'pre', 'p']);
  assert.equal(page.all('a')[0].attrs.href, 'https://a.b');
  assert.equal(page.all('pre')[0].text, '## not a heading\n| x |');
  assert.deepEqual(page.all('td').map(c => c.text), ['x', 'y']);
});
