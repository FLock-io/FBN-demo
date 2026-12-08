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
  assert.match(line({ status: 'unreachable' }), /^Not uploaded \(unreachable\)\. Retry later/);
  assert.equal(line({ status: 'off', mode: 'never' }), 'Uploads are off (mode: never).');
  assert.equal(line({ status: 'not_saved' }), undefined);
  assert.equal(line(undefined), undefined);
});
