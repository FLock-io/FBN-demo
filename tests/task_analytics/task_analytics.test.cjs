const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('web/task-analytics/task-analytics.js', 'utf8');

function harness(configs, {panel = null, confirm = true} = {}) {
  const ids = ['analytics-error', 'analytics-notice', 'analytics-form', 'refresh-library', 'run', 'clear-analytics', 'model', 'reasoning', 'provider', 'tool-excerpts', 'library-status', 'status-heading', 'status-badge', 'status-message', 'status-progress', 'status-details', 'report-links', 'status-output'];
  const elements = new Map(ids.map(id => [id, {
    id, value: '', textContent: '', hidden: false, disabled: false, className: '', dataset: {},
    listeners: {},
    replaceChildren() {}, append() {}, setAttribute() {},
    addEventListener(type, handler) { (this.listeners[type] ||= []).push(handler); },
    dispatch(type) { for (const handler of this.listeners[type] || []) handler({target:this}); },
  }]));
  if (panel) elements.set('analytics-configuration', {
    open: Boolean(panel.open), listeners: {},
    addEventListener(type, handler) { (this.listeners[type] ||= []).push(handler); },
    dispatch(type) { for (const handler of this.listeners[type] || []) handler({target:this}); },
  });
  for (const element of elements.values()) {
    let value = element.value;
    Object.defineProperty(element, 'value', {get() {return value;}, set(next) {value = String(next);}});
  }
  elements.get('model').value = 'gpt-6.1-sol';
  elements.get('reasoning').value = 'medium';
  elements.get('provider').value = 'codex';
  elements.get('tool-excerpts').value = '12';
  let calls = 0;
  const events = [];
  const context = {
    document: {getElementById: id => elements.get(id), createElement: () => ({textContent: '', append() {}})},
    location: {hostname: '127.0.0.1'},
    window: {confirm() { return confirm; }, dispatchEvent(event) { events.push(event); }},
    CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
    fetch: async (path, options) => {
      calls += 1;
      const data = await configs.shift();
      if (!data) throw Error(`unexpected request: ${path}`);
      if (data instanceof Error) throw data;
      return {ok: true, json: async () => data};
    },
    setTimeout: () => 1,
    clearTimeout() {},
    Promise, Object, Number, String, Array, Boolean, JSON, Error, Set,
  };
  vm.runInNewContext(source, context);
  return {elements, events, get calls() { return calls; }};
}

function config(model = 'server-default') {
  return {
    model,
    reasoning: 'high',
    provider: 'codex',
    tool_excerpts: 12,
    summary_library: {input_dir: '/workspace/data/local/summary-library', analytics_output_dir: '/workspace/data/local/session-analytics', count: 2},
  };
}

async function flush() {
  await Promise.resolve();
  await Promise.resolve();
  await Promise.resolve();
  await new Promise(resolve => setTimeout(resolve, 0));
}

test('refreshing the library preserves user-selected evaluator settings', async () => {
  const page = harness([config(), config('new-default')]);
  await flush();
  page.elements.get('model').value = 'my-model';
  page.elements.get('reasoning').value = 'low';
  page.elements.get('provider').value = 'openai-responses';
  page.elements.get('tool-excerpts').value = '3';
  await page.elements.get('refresh-library').onclick();
  assert.equal(page.elements.get('model').value, 'my-model');
  assert.equal(page.elements.get('reasoning').value, 'low');
  assert.equal(page.elements.get('provider').value, 'openai-responses');
  assert.equal(page.elements.get('tool-excerpts').value, '3');
  assert.equal(page.elements.get('library-status').dataset.count, '2');
  assert.equal(page.calls, 2);
});

test('a legacy config without library metadata cannot trigger an analytics run', async () => {
  const legacy = {input_dir: '/old/arbitrary/path', output_dir: '/old/output', model: 'gpt-6.1-sol'};
  const page = harness([legacy, legacy]);
  await flush();
  page.elements.get('analytics-form').onsubmit({preventDefault() {}});
  await flush();
  assert.match(page.elements.get('analytics-error').textContent, /stored session library/i);
  assert.equal(page.calls, 2);
});


test('clearing analytics confirms deletion and refreshes results while preserving settings', async () => {
  const page = harness([config(), {status:'completed'}, config('changed-default')]);
  await flush();
  page.elements.get('model').value = 'chosen-model';
  await page.elements.get('clear-analytics').onclick();
  assert.equal(page.elements.get('model').value, 'chosen-model');
  const complete = page.events.filter(event => event.type === 'fbn:analytics-operation-complete');
  assert.equal(complete.length, 1);
  assert.equal(complete[0].detail.operation, 'clear');
  assert.match(page.elements.get('analytics-notice').textContent, /data cleared/);
});

test('cancelling cleanup makes no deletion request', async () => {
  const page = harness([config()], {confirm:false});
  await flush();
  await page.elements.get('clear-analytics').onclick();
  assert.equal(page.calls, 1);
  assert.equal(page.events.length, 0);
});

test('a polled run notifies the combined page after it reaches a terminal state', async () => {
  const page = harness([config(), config(), {job_id:'run-1',status:'running'}, {job_id:'run-1',status:'completed'}, config()]);
  await flush();
  page.elements.get('analytics-form').onsubmit({preventDefault() {}});
  await flush();
  const start = page.events.find(event => event.type === 'fbn:analytics-operation-started');
  const complete = page.events.filter(event => event.type === 'fbn:analytics-operation-complete');
  assert.equal(start.detail.operation, 'run');
  assert.equal(complete.length, 1);
  assert.equal(complete[0].detail.status, 'completed');
  assert.equal(page.elements.get('run').disabled, false);
});

test('collapsed configuration makes no startup request and loads only on its first open', async () => {
  const page = harness([config()], {panel:{open:false}});
  await flush();
  assert.equal(page.calls, 0);
  for (const id of ['run','clear-analytics']) assert.equal(page.elements.get(id).disabled, true);
  assert.equal(page.elements.get('refresh-library').disabled, false);
  const panel = page.elements.get('analytics-configuration');
  panel.open = true;
  panel.dispatch('toggle');
  await flush();
  assert.equal(page.calls, 1);
  assert.equal(page.elements.get('model').value, 'server-default');
  assert.equal(page.elements.get('run').disabled, false);
  panel.open = false; panel.dispatch('toggle');
  panel.open = true; panel.dispatch('toggle');
  await flush();
  assert.equal(page.calls, 1);
});

test('an initially open configuration starts loading immediately and deduplicates toggle requests', async () => {
  let resolve;
  const pending = new Promise(done => { resolve = done; });
  const page = harness([pending], {panel:{open:true}});
  const panel = page.elements.get('analytics-configuration');
  assert.equal(page.calls, 1);
  panel.dispatch('toggle');
  panel.open = false; panel.dispatch('toggle');
  panel.open = true; panel.dispatch('toggle');
  assert.equal(page.calls, 1);
  for (const id of ['refresh-library','run','clear-analytics']) assert.equal(page.elements.get(id).disabled, true);
  page.elements.get('model').value = 'chosen-model';
  page.elements.get('model').dispatch('input');
  page.elements.get('reasoning').value = 'low';
  page.elements.get('reasoning').dispatch('change');
  resolve(config());
  await flush();
  assert.equal(page.elements.get('model').value, 'chosen-model');
  assert.equal(page.elements.get('reasoning').value, 'low');
  assert.equal(page.elements.get('run').disabled, false);
});

test('programmatically opening configuration after missing results initializes the controls', async () => {
  const page = harness([config()], {panel:{open:false}});
  const panel = page.elements.get('analytics-configuration');
  panel.open = true;
  panel.dispatch('toggle');
  await flush();
  assert.equal(page.calls, 1);
  assert.equal(page.elements.get('library-status').dataset.count, '2');
  assert.equal(page.elements.get('run').disabled, false);
});

test('failed initial loading leaves a usable retry and keeps operation buttons disabled', async () => {
  const page = harness([Error('temporary service error'), config()], {panel:{open:true}});
  await flush();
  assert.match(page.elements.get('status-message').textContent, /temporary service error/);
  assert.match(page.elements.get('analytics-notice').textContent, /Refresh available sessions/);
  for (const id of ['run','clear-analytics']) assert.equal(page.elements.get(id).disabled, true);
  assert.equal(page.elements.get('refresh-library').disabled, false);
  await page.elements.get('refresh-library').onclick();
  assert.equal(page.calls, 2);
  assert.equal(page.elements.get('run').disabled, false);
  assert.equal(page.elements.get('model').value, 'server-default');
  assert.equal(page.elements.get('status-badge').textContent, 'ready');
});
