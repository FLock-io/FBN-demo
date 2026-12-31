// The pi command reports each upload outcome in one line and never claims an unconfirmed upload.
const test = require('node:test');
const assert = require('node:assert/strict');
const { resolve } = require('node:path');
const { pathToFileURL } = require('node:url');

let extension;
test.before(async () => {
  extension = await import(pathToFileURL(resolve('.pi/extensions/fbn-session-analysis.ts')));
});

test('upload outcomes map to plain messages', () => {
  const line = (upload) => extension.uploadLine(upload, '/fictional/report.json');
  assert.equal(line({ status: 'uploaded', receipt_id: 'cmfictional01' }), 'Uploaded to FBN (receipt cmfictional01).');
  assert.equal(line({ status: 'duplicate' }), 'Already uploaded to FBN.');
  assert.equal(line({ status: 'no_answer' }), 'Not uploaded: the upload question was dismissed.');
  assert.match(line({ status: 'setup_incomplete' }), /own terminal/);
  assert.equal(line({ status: 'unreachable' }), 'Not uploaded (unreachable).');
  assert.equal(line({ status: 'off', mode: 'never' }), 'Uploads are off (mode: never).');
  assert.equal(line({ status: 'not_saved' }), undefined);
  assert.equal(line(undefined), undefined);
});

test('pi offers only a fingerprint-checked retry for the same report', () => {
  const file = '/fictional/a b.json';
  const fingerprint = 'a'.repeat(64);
  const failure = { status: 'unexpected_response', confirmation: 'unconfirmed', file, fingerprint, retry: true };
  const line = (upload) => extension.uploadLine(upload, file);
  assert.ok(line(failure).includes(`retry FILE --fingerprint ${fingerprint}`));
  assert.doesNotMatch(line(failure), /send |a b.json/);
  const history = { status: 'uploaded', receipt_id: 'receipt', history_status: 'not_recorded', file, fingerprint, retry: true };
  assert.match(line(history), /receipt.*history.*retry FILE --fingerprint/);
  for (const change of [{ retry: undefined }, { fingerprint: undefined }, { fingerprint: 'invalid' }, { file: 'changed' }]) {
    assert.doesNotMatch(line({ ...failure, ...change }), /retry FILE|send /);
  }
  for (const status of ['declined', 'submission_changed', 'upload_mode_changed']) {
    assert.doesNotMatch(line({ status, file, fingerprint, retry: true }), /retry FILE|send /);
  }
  assert.match(line({ status: 'upload_mode_changed' }), /upload setting changed/i);
});
