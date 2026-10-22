const assert = require('node:assert/strict');
const {test} = require('node:test');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const vm = require('node:vm');
const bootstrap = readFileSync(resolve(__dirname, '../../web/observatory/assets/dashboard.js'), 'utf8');

// Exercise the actual loader with unavailable local data. The conceptual product
// must still load its complete gallery, rather than the reduced saved-data view.
async function openDashboard(page, search, available = false) {
  const elements = new Map();
  const element = selector => {
    if (!elements.has(selector)) elements.set(selector, {
      value: '', innerHTML: '', textContent: '', disabled: false,
      before() {}, append() {}, setAttribute() {},
      querySelectorAll: () => [element('#dashboard-start'), element('#dashboard-end')],
    });
    return elements.get(selector);
  };
  const scripts = [], requests = [], rendered = [];
  const context = {
    URL, URLSearchParams, location: {
      search, origin: 'http://127.0.0.1:8775',
      href: `http://127.0.0.1:8775/observatory/${page}.html${search}`,
      pathname: `/observatory/${page}.html`,
    },
    // A previously selected personal source must not override the default preview.
    sessionStorage: {getItem: () => 'personal'},
    document: {
      body: {dataset: {view: page}, append(tag) {scripts.push(tag.src); tag.onload();}},
      querySelector: s => s === '.intro' ? null : element(s),
      querySelectorAll: () => [], createElement: type => ({...element(type)}),
    },
    window: {FBNPersonalDashboard: ctx => rendered.push(ctx)},
    fetch: async url => {
      requests.push(url);
      if (!available) throw Error('No captured data is available');
      return {ok: true, json: async () => ({window: {start: '2026-10-09', end: '2026-10-15'}, tasks: []})};
    },
  };
  vm.runInNewContext(bootstrap, context);
  await new Promise(setImmediate);
  return {scripts, requests, rendered, elements};
}

for (const page of ['index', '01-task-atlas', '02-interaction-lens', '03-value-frontier',
  '04-comparison-lab', '05-plugin-companion', '06-community-experience']) {
  for (const search of ['', '?source=demo', '?source=community']) {
    test(`${page} ${search || '(default)'} preserves the full preview without captured data`, async () => {
      const result = await openDashboard(page, search);
      assert.deepEqual(result.scripts, ['assets/community.js', 'assets/app.js']);
      assert.equal(result.requests.length, 0);
      assert.equal(result.rendered.length, 0);
      assert.equal(result.elements.get('#dashboard-source').value, 'demo');
      assert.equal(result.elements.get('#dashboard-start').disabled, true);
    });
  }
}
for (const [source, mode] of [['personal', 'actual'], ['enriched', 'synthetic']]) {
  test(`explicit ${source} still opens the working saved enrichment view`, async () => {
    const result = await openDashboard('06-community-experience', `?source=${source}`, true);
    assert.deepEqual(result.scripts, ['assets/personal.js']);
    assert.equal(new URL(result.requests[0], 'http://127.0.0.1').searchParams.get('mode'), mode);
    assert.equal(result.rendered[0].source, source);
    assert.equal(result.elements.get('#dashboard-start').disabled, false);
  });
}
