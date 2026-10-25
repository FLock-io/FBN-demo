const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const vm = require('node:vm');
const source = readFileSync(resolve(__dirname, '../../web/capabilities/plugin.js'), 'utf8');
const fixture = readFileSync(resolve(__dirname, 'fixtures/summary-reader.json'), 'utf8');
const blocked = () => { throw Error('Network/storage access is forbidden in this reader'); };
const context = {module: {exports: {}}, TextEncoder, fetch: blocked, XMLHttpRequest: blocked, WebSocket: blocked,
  localStorage: new Proxy({}, {get: blocked}), sessionStorage: new Proxy({}, {get: blocked})};
vm.runInNewContext(source, context);
const {parseSummary, renderSummary, installReader, display, MAX_BYTES} = context.module.exports;

class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.listeners = {}; this.attributes = {}; this.hidden = false; this.value = ''; this.classList = {add() {}, remove() {}}; }
  set textContent(value) { this.content = String(value); this.children = []; }
  get textContent() { return (this.content || '') + this.children.map(c => c.textContent).join(' '); }
  set innerHTML(_) { throw Error('Untrusted content must never enter innerHTML'); }
  appendChild(child) { child.parent = this; this.children.push(child); return child; }
  replaceChildren() { this.children = []; this.content = ''; }
  addEventListener(name, listener) { this.listeners[name] = listener; }
  setAttribute(key, value) { this.attributes[key] = value; }
  remove() { this.parent.children = this.parent.children.filter(n => n !== this); }
  focus() { this.focused = true; }
}
function harness() {
  const elements = new Map(['summary-file', 'summary-drop', 'reader-reset', 'reader-result', 'reader-error', 'reader-status', 'summary-paste', 'reader-paste-open'].map(id => ['#' + id, new Element('div')]));
  const created = [];
  const doc = {querySelector: id => elements.get(id), createElement: tag => { const node = new Element(tag); created.push(node); return node; }};
  const page = new Element('window');
  const reader = installReader(doc, page);
  return {doc, page, reader, elements, created, result: elements.get('#reader-result')};
}
const file = (name, content = fixture, size = content.length) => ({name, size, text: async () => content});

test('accepts current session, task and legacy task formats; preserves zero and false', () => {
  assert.equal(parseSummary(fixture).session, true);
  for (const schema of ['fbn-task-summary-1', 'fbn-task-summary-0']) assert.equal(parseSummary(JSON.stringify({schema})).session, false);
  assert.equal(display(0), '0'); assert.equal(display(false), 'No'); assert.equal(display(null), 'Unknown'); assert.equal(display('unknown'), 'Unknown');
  assert.equal(parseSummary('\uFEFF' + fixture).data.revision, 2);
});
test('rejects invalid JSON, top-level shapes, unsupported schemas and conflicting scope', () => {
  for (const input of ['{broken', '[]', 'false', 'null', '{}', '{"schema":"other"}', '{"schema":"fbn-session-summary-1","scope":{"type":"task"}}']) assert.throws(() => parseSummary(input));
});
test('missing or malformed optional fields yield notices and readable unknowns', () => {
  for (const data of [{schema: 'fbn-session-summary-1'}, {schema: 'fbn-session-summary-1', usage: [], nature: {description: []}, configuration: 'bad', conversation: {messages: [null, 0, {}], extraction_records: [null]}}]) {
    const h = harness(), parsed = parseSummary(JSON.stringify(data));
    assert.ok(parsed.warnings.length); assert.doesNotThrow(() => renderSummary(h.doc, h.result, parsed, 'partial.json'));
    assert.match(h.result.textContent, /Unknown/);
    if (!data.nature) assert.match(h.result.textContent, /Later requests \/ requirements \(Unknown\)/);
  }
});
test('renders rules-v3, coverage, revisions, original-source false and literal hostile text safely', () => {
  const h = harness(), data = JSON.parse(fixture);
  data.nature.description.initial_request = '<img src="https://invalid.example/private" onerror="alert(1)">';
  data.usage.tool_names = {'<script>bad()</script>': 0};
  renderSummary(h.doc, h.result, parseSummary(JSON.stringify(data)), '<b>fake.json</b>');
  assert.match(h.result.textContent, /<img src=/); assert.match(h.result.textContent, /<script>bad\(\)<\/script>/);
  assert.match(h.result.textContent, /rules-v3/); assert.match(h.result.textContent, /Revision 2/);
  assert.match(h.result.textContent, /Original source refreshed No/);
  assert.equal(h.created.some(n => ['script', 'img', 'iframe', 'a'].includes(n.tag)), false);
});
test('file reading, repeat selection, cancellation, invalid file and reset stay local', async () => {
  const h = harness();
  await h.reader.openFiles([file('sample.json')]); assert.equal(h.result.hidden, false);
  const first = h.result.textContent; await h.reader.openFiles([]); assert.equal(h.result.textContent, first);
  await h.reader.openFiles([file('sample.json')]); assert.equal(h.result.textContent, first);
  await h.reader.openFiles([file('invalid.json', '{bad')]); assert.equal(h.result.hidden, true); assert.match(h.elements.get('#reader-error').textContent, /not valid JSON/);
  await h.reader.openFiles([file('other.txt')]); assert.match(h.elements.get('#reader-error').textContent, /\.json/);
  await h.reader.openFiles([file('large.json', '', MAX_BYTES + 1)]); assert.match(h.elements.get('#reader-error').textContent, /64 MB/);
  h.reader.clear(); assert.equal(h.result.children.length, 0); assert.equal(h.elements.get('#reader-error').hidden, true);
});
test('a reset or later file wins over an older asynchronous read', async () => {
  const h = harness(); let finish;
  const slow = h.reader.openFiles([{name: 'slow.json', size: 1, text: () => new Promise(resolve => { finish = resolve; })}]);
  h.reader.clear(); finish(fixture); await slow; assert.equal(h.result.hidden, true);
  const older = h.reader.openFiles([{name: 'older.json', size: 1, text: () => new Promise(resolve => { finish = resolve; })}]);
  await h.reader.openFiles([file('newer.json')]); finish(fixture); await older;
  assert.match(h.result.textContent, /newer.json/); assert.doesNotMatch(h.result.textContent, /older.json/);
});
test('drop handler rejects multiple files and page navigation clears retained content', async () => {
  const h = harness(); let prevented = false;
  h.elements.get('#summary-drop').listeners.drop({preventDefault: () => { prevented = true; }, dataTransfer: {files: [file('a.json'), file('b.json')]}});
  await new Promise(setImmediate); assert.equal(prevented, true); assert.match(h.elements.get('#reader-error').textContent, /one summary/);
  await h.reader.openFiles([file('sample.json')]); h.page.listeners.pagehide(); assert.equal(h.result.hidden, true); assert.equal(h.result.textContent, '');
  h.page.listeners.pageshow({persisted: true}); assert.equal(h.elements.get('#summary-file').value, '');
});
test('paste flow uses the same parser, reports errors and clears input', async () => {
  const h = harness(), paste = h.elements.get('#summary-paste');
  paste.value = fixture; h.elements.get('#reader-paste-open').listeners.click();
  await new Promise(setImmediate); assert.equal(h.result.hidden, false); assert.equal(paste.value, '');
  assert.match(h.result.textContent, /Pasted summary.json/);
  paste.value = '{bad'; h.elements.get('#reader-paste-open').listeners.click();
  await new Promise(setImmediate); assert.equal(h.result.hidden, true); assert.match(h.elements.get('#reader-error').textContent, /not valid JSON/);
});

module.exports = {harness, parseSummary, renderSummary};
