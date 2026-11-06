const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');

const source = fs.readFileSync('web/task-analytics/session-analysis.js', 'utf8');
const legacyFormDefaults = `
  <section id="session-analysis-panel" hidden>
    <input id="session-analysis-save-submission" type="checkbox" checked>
    <label id="session-analysis-archive-label" hidden></label>
    <pre id="session-analysis-preview" hidden></pre>
    <button id="session-analysis-download" hidden></button>
  </section>`;
const PRIVATE = 'FICTIONAL_PRIVATE_SESSION_UI_MARKER';
const profile = {model: 'gpt-6-luna', reasoning_effort: 'medium', harness: 'codex'};
function submission() {
  return JSON.parse(execFileSync('python3', ['-c', `import json
from fbn.session_analysis.submission import build_submission
from fbn.session_analysis.config import resolve_profile
print(json.dumps(build_submission({}, {'schema':'fbn-session-analytics-1','quality':{'processing_status':'complete'}}, resolve_profile(), [])))`], {encoding: 'utf8'}));
}

function harness(handle, {config = profile} = {}) {
  const elements = new Map();
  const requests = [], blobs = [], downloads = [], windowListeners = new Map();
  class Element {
    constructor(id) {
      this.id = id;
      const tag = legacyFormDefaults.match(new RegExp('<[^>]*\\bid="' + id + '"[^>]*>'))?.[0] || '';
      this.checked = /\bchecked(?:\s|>|=)/.test(tag);
      this.required = /\brequired(?:\s|>|=)/.test(tag);
      this.hidden = /\bhidden(?:\s|>|=)/.test(tag);
      this.disabled = false;
      this.value = '';
      this.textContent = '';
      this.listeners = new Map();
    }
    addEventListener(type, listener) {
      if (!this.listeners.has(type)) this.listeners.set(type, []);
      this.listeners.get(type).push(listener);
    }
    async dispatch(type) {
      await Promise.all((this.listeners.get(type) || []).map(listener => listener({target: this, preventDefault() {}})));
    }
    click() { downloads.push({href: this.href, filename: this.download}); }
  }
  const element = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const context = {
    document: {getElementById: element, createElement: () => new Element('created-link')},
    window: {addEventListener(type, listener) {windowListeners.set(type, listener);}},
    Blob, JSON, Promise, Error, String, Object, encodeURIComponent,
    URL: {createObjectURL(blob) {blobs.push(blob); return 'blob:fictional-public-download';}, revokeObjectURL() {}},
    setTimeout(callback) {queueMicrotask(callback); return 1;},
    fetch: async (url, options = {}) => {
      const request = {url, method: options.method || 'GET', body: options.body ? JSON.parse(options.body) : undefined};
      requests.push(request);
      const response = url.endsWith('/config') ? {data: config} : await handle(request, {element});
      return {ok: response.ok !== false, json: async () => response.data};
    },
  };
  vm.runInNewContext(source, context);
  return {element, requests, blobs, downloads,
    submit: () => element('session-analysis-form').dispatch('submit'),
    download: () => element('session-analysis-download').dispatch('click'),
    pagehide: () => windowListeners.get('pagehide')(),
    outputText: () => ['session-analysis-status', 'session-analysis-preview', 'session-analysis-profile'].map(id => element(id).textContent).join('\n'),
  };
}
async function flush() { await new Promise(resolve => setImmediate(resolve)); }

test('the Task Analytics page loads the saved-results viewer without model-run controls', () => {
  const html = fs.readFileSync('web/task-analytics/index.html', 'utf8');
  assert.match(html, /<script src="\/task-analytics\/saved-results\.js" defer>/);
  assert.match(html, /id="saved-results"/);
  assert.doesNotMatch(html, /id="(?:analytics-configuration|session-analysis-form|analytics-form)"/);
  assert.doesNotMatch(html, /src="\/task-analytics\/(?:session-analysis|task-analytics)\.js"/);
});

test('resolved evaluator saves submissions by default with an optional path and archive off', async () => {
  const page = harness(() => {throw Error('Unexpected job request');});
  await flush();
  assert.equal(page.element('session-analysis-panel').hidden, false);
  assert.equal(page.element('session-analysis-profile').textContent, 'Evaluator: gpt-6-luna · medium reasoning · codex');
  assert.equal(page.element('session-analysis-save-submission').checked, true);
  assert.equal(page.element('session-analysis-submission-label').hidden, false);
  assert.equal(page.element('session-analysis-submission-path').required, false);
  assert.equal(page.element('session-analysis-save-archive').checked, false);
  assert.equal(page.element('session-analysis-archive-label').hidden, true);
  assert.equal(page.element('session-analysis-archive-path').required, false);
  assert.equal(page.requests.length, 1);
});

test('a backend optout overrides the HTML default without enabling saving from a destination', async () => {
  const record = submission();
  const page = harness(request => ({data: request.url.endsWith('/start') ? {status: 'complete', submission: record} : {valid: true}}),
    {config: {...profile, save_submission: false}});
  await flush();
  assert.equal(page.element('session-analysis-save-submission').checked, false);
  assert.equal(page.element('session-analysis-submission-label').hidden, true);
  assert.equal(page.element('session-analysis-submission-path').required, false);
  assert.equal(page.element('session-analysis-save-archive').checked, false);
  page.element('session-analysis-source').value = '/fictional/session.jsonl';
  page.element('session-analysis-submission-path').value = '/fictional/' + PRIVATE + '.json';
  await page.submit();
  const start = page.requests.find(request => request.url.endsWith('/start'));
  assert.deepEqual(start.body, {session_file: '/fictional/session.jsonl', save_submission: false, save_private_archive: false});
  assert.equal(page.outputText().includes(PRIVATE), false);
});

test('unsupported profile responses cannot expose arbitrary configuration values', async () => {
  const page = harness(() => {throw Error('Unexpected job request');},
    {config: {model: PRIVATE, reasoning_effort: PRIVATE, harness: PRIVATE}});
  await flush();
  assert.equal(page.element('session-analysis-panel').hidden, true);
  assert.equal(page.element('session-analysis-profile').textContent, '');
  assert.equal(page.outputText().includes(PRIVATE), false);
});

test('save choices remain independent and destinations alone enable neither save', async () => {
  const record = submission();
  const page = harness(request => ({data: request.url.endsWith('/start') ? {status: 'complete', submission: record} : {valid: true}}));
  await flush();
  page.element('session-analysis-source').value = '/fictional/' + PRIVATE + '.jsonl';
  const saveSubmission = page.element('session-analysis-save-submission');
  saveSubmission.checked = false;
  await saveSubmission.dispatch('change');
  page.element('session-analysis-submission-path').value = '/fictional/submission.json';
  page.element('session-analysis-archive-path').value = '/fictional/archive.json';
  await page.submit();
  let starts = page.requests.filter(request => request.url.endsWith('/start'));
  assert.deepEqual(starts[0].body, {session_file: '/fictional/' + PRIVATE + '.jsonl', save_submission: false, save_private_archive: false});
  saveSubmission.checked = true;
  await saveSubmission.dispatch('change');
  assert.equal(page.element('session-analysis-submission-label').hidden, false);
  assert.equal(page.element('session-analysis-submission-path').required, false);
  assert.equal(page.element('session-analysis-save-archive').checked, false);
  await page.submit();
  starts = page.requests.filter(request => request.url.endsWith('/start'));
  assert.equal(starts[1].body.submission_path, '/fictional/submission.json');
  assert.equal(starts[1].body.save_private_archive, false);
  assert.equal('private_archive_path' in starts[1].body, false);
  saveSubmission.checked = false;
  await saveSubmission.dispatch('change');
  const saveArchive = page.element('session-analysis-save-archive');
  saveArchive.checked = true;
  await saveArchive.dispatch('change');
  assert.equal(page.element('session-analysis-archive-path').required, true);
  await page.submit();
  starts = page.requests.filter(request => request.url.endsWith('/start'));
  assert.equal(starts[2].body.save_submission, false);
  assert.equal('submission_path' in starts[2].body, false);
  assert.equal(starts[2].body.private_archive_path, '/fictional/archive.json');
  assert.equal(page.element('session-analysis-submission-path').required, false);
});

test('default saving omits a blank destination and keeps the optional name outside the submission', async () => {
  const record = submission();
  const page = harness(request => ({data: request.url.endsWith('/start') ? {status: 'complete', submission: record} : {valid: true}}));
  await flush();
  page.element('session-analysis-source').value = '/fictional/session.jsonl';
  page.element('session-analysis-submission-path').value = '   ';
  await page.submit();
  let starts = page.requests.filter(request => request.url.endsWith('/start'));
  assert.deepEqual(starts[0].body, {session_file: '/fictional/session.jsonl', save_submission: true, save_private_archive: false});
  page.element('session-analysis-name').value = ' Fictional report ';
  await page.submit();
  starts = page.requests.filter(request => request.url.endsWith('/start'));
  assert.equal(starts[1].body.session_name, 'Fictional report');
  assert.equal('submission_path' in starts[1].body, false);
  assert.equal('private_archive_path' in starts[1].body, false);
  assert.equal('session_name' in JSON.parse(page.element('session-analysis-preview').textContent), false);
});

test('queued and running jobs publish and download only the validated restricted result', async () => {
  const record = submission();
  let polls = 0, validated = false;
  const page = harness((request, {element}) => {
    if (request.url.endsWith('/start')) return {data: {job_id: 'public-job', status: 'queued', narrative: PRIVATE}};
    if (request.url.includes('/jobs/')) {
      assert.equal(element('session-analysis-preview').hidden, true);
      return {data: ++polls === 1 ? {job_id: 'public-job', status: 'running', diagnostic: PRIVATE} : {job_id: 'public-job', status: 'complete', submission: record, narrative: PRIVATE}};
    }
    assert.equal(request.url, '/api/session-analysis/validate');
    assert.deepEqual(request.body, {record});
    assert.equal(element('session-analysis-preview').hidden, true);
    assert.equal(element('session-analysis-preview').textContent, '');
    validated = true;
    return {data: {valid: true}};
  });
  await flush();
  page.element('session-analysis-source').value = '/fictional/' + PRIVATE + '.jsonl';
  await page.submit();
  assert.equal(validated, true);
  assert.equal(polls, 2);
  assert.equal(page.element('session-analysis-preview').hidden, false);
  assert.deepEqual(JSON.parse(page.element('session-analysis-preview').textContent), record);
  assert.equal(page.element('session-analysis-run').disabled, false);
  assert.equal(page.requests.some(request => request.url.includes(PRIVATE)), false);
  assert.equal(page.outputText().includes(PRIVATE), false);
  await page.download();
  assert.deepEqual(page.downloads.map(item => item.filename), ['submission.json']);
  const downloaded = await page.blobs[0].text();
  assert.deepEqual(JSON.parse(downloaded), record);
  assert.equal(downloaded.includes(PRIVATE), false);
});

test('preview and download stay unavailable while validation is pending or rejected', async () => {
  let release;
  const pendingValidation = new Promise(resolve => {release = resolve;});
  const invalid = {...submission(), narrative: PRIVATE};
  const page = harness(request => request.url.endsWith('/start') ? {data: {status: 'complete', submission: invalid}} : pendingValidation);
  await flush();
  const running = page.submit();
  await flush();
  assert.equal(page.element('session-analysis-preview').hidden, true);
  assert.equal(page.outputText().includes(PRIVATE), false);
  await page.download();
  assert.equal(page.blobs.length, 0);
  release({ok: false, data: {error: PRIVATE}});
  await running;
  assert.equal(page.element('session-analysis-preview').hidden, true);
  assert.equal(page.element('session-analysis-download').hidden, true);
  assert.equal(page.outputText().includes(PRIVATE), false);
  assert.equal(page.element('session-analysis-run').disabled, false);
});

test('failed and deferred jobs expose no raw error or private response details', async () => {
  for (const status of ['failed', 'deferred']) {
    const page = harness(() => ({data: {status, error_code: PRIVATE, diagnostic: PRIVATE, narrative: PRIVATE}}));
    await flush();
    await page.submit();
    assert.equal(page.outputText().includes(PRIVATE), false);
    assert.equal(page.element('session-analysis-preview').hidden, true);
    assert.equal(page.element('session-analysis-download').hidden, true);
    assert.equal(page.requests.some(request => request.url.endsWith('/validate')), false);
  }
});

test('request exceptions are generic and navigation releases the result and input paths', async () => {
  const failed = harness(() => {throw Error(PRIVATE);});
  await flush();
  await failed.submit();
  assert.equal(failed.outputText().includes(PRIVATE), false);
  assert.match(failed.element('session-analysis-status').textContent, /unavailable/i);
  const record = submission();
  const page = harness(request => ({data: request.url.endsWith('/start') ? {status: 'complete', submission: record} : {valid: true}}));
  await flush();
  for (const id of ['source', 'name', 'submission-path', 'archive-path']) page.element('session-analysis-' + id).value = PRIVATE;
  await page.submit();
  page.pagehide();
  for (const id of ['source', 'name', 'submission-path', 'archive-path']) assert.equal(page.element('session-analysis-' + id).value, '');
  assert.equal(page.element('session-analysis-preview').textContent, '');
  await page.download();
  assert.equal(page.blobs.length, 0);
});
