// The pi command offers browser login when an upload needs it, then sends the saved report.
const test = require('node:test');
const assert = require('node:assert/strict');
const { mkdtempSync, writeFileSync, readFileSync, rmSync, existsSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join, resolve } = require('node:path');
const { pathToFileURL } = require('node:url');

// Fictional launchers in place of the analysis and the upload command.
const folder = mkdtempSync(join(tmpdir(), 'fbn-pi-login-'));
const calls = join(folder, 'calls.txt');
const fingerprint = 'b'.repeat(64);
const report = join(folder, 'report.json');
const session = join(folder, 'session.jsonl');
process.env.FBN_SESSION_ANALYSIS_LAUNCHER = join(folder, 'fbn_session_analysis.py');

let extension;
test.before(async () => {
  writeFileSync(session, '');
  writeFileSync(process.env.FBN_SESSION_ANALYSIS_LAUNCHER, `import json, os
print(json.dumps({"status": "complete", "saved_submission": ${JSON.stringify(report)}, "submission": {}, "upload": json.loads(os.environ["FICTIONAL_UPLOAD"])}))
`);
  writeFileSync(join(folder, 'fbn_upload.py'), `import json, os, sys
open(${JSON.stringify(calls)}, "a").write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1] == "login":
    print(json.dumps({"status": "waiting", "url": "https://fbn.example/connect?state=fictional"}), flush=True)
    result = os.environ["FICTIONAL_LOGIN"]
    print(json.dumps({"status": result, "message": "You declined the connection. Nothing was changed."}))
elif sys.argv[1] == "decide":
    print(os.environ["FICTIONAL_DECISION"])
elif sys.argv[1] == "retry":
    print(json.dumps({"status": "uploaded", "receipt_id": "cmfictional01"}))
else:
    raise ValueError("unexpected command")
`);
  extension = await import(pathToFileURL(resolve('.pi/extensions/fbn-session-analysis.ts')));
});
test.after(() => rmSync(folder, { recursive: true, force: true }));

async function run(choice, login = 'connected', upload = { mode: 'auto', status: 'setup_incomplete', fingerprint },
    decision = { status: 'uploaded', receipt_id: 'cmfictional01' }) {
  process.env.FICTIONAL_DECISION = JSON.stringify(decision);
  process.env.FICTIONAL_UPLOAD = JSON.stringify(upload);
  process.env.FICTIONAL_LOGIN = login;
  rmSync(calls, { force: true });
  let command;
  extension.default({ on() {}, registerCommand: (_name, definition) => { command = definition; } });
  const seen = { asked: [], widgets: [], notice: '' };
  await command.handler('', {
    hasUI: true,
    waitForIdle: async () => {},
    sessionManager: { getSessionFile: () => session },
    ui: {
      setStatus() {},
      setWidget: (_key, lines) => lines && seen.widgets.push(lines.join('\n')),
      notify: (text) => { seen.notice = text; },
      select: async (question, options) => { seen.asked.push([question, options]); return Array.isArray(choice) ? choice.shift() : choice; },
    },
  });
  seen.calls = existsSync(calls) ? readFileSync(calls, 'utf8').trim().split('\n') : [];
  return seen;
}

test('an approved login is followed by the upload the person asked for', async () => {
  const seen = await run('Connect in the browser');
  assert.deepEqual(seen.asked, [['Connect your FBN account to upload this report?', ['Connect in the browser', 'Not now']]]);
  assert.deepEqual(seen.calls, ['login --json', `retry ${report} --fingerprint ${fingerprint}`]);
  assert.match(seen.widgets.at(-1), /https:\/\/fbn\.example\/connect/);
  assert.match(seen.notice, /Uploaded to FBN \(receipt cmfictional01\)/);
});

test('pi passes the reviewed fingerprint and fails closed when it is missing', async () => {
  const pending = { mode: 'ask', status: 'awaiting_decision', file: report, fingerprint,
    question: { field: 'share', question: 'Share?', answers: [{ label: 'Yes', value: 'upload' }, { label: 'No', value: 'decline' }] } };
  const seen = await run('Yes', 'connected', pending);
  assert.deepEqual(seen.calls, [`decide --file ${report} --field share --value upload --fingerprint ${fingerprint}`]);
  for (const noFingerprint of [{ ...pending, fingerprint: undefined }, { mode: 'auto', status: 'setup_incomplete' }]) {
    const stopped = await run('Yes', 'connected', noFingerprint);
    assert.deepEqual(stopped.asked, []);
    assert.deepEqual(stopped.calls, []);
    assert.match(stopped.notice, /Review the report again/);
  }
});

test('an unfinished login uploads nothing and says why', async () => {
  const seen = await run('Connect in the browser', 'login_declined');
  assert.deepEqual(seen.calls, ['login --json']);
  assert.match(seen.notice, /Not uploaded: You declined the connection\. Nothing was changed\./);
  assert.doesNotMatch(seen.notice, /retry |send /i);
});

test('without the person\'s choice no login starts', async () => {
  for (const choice of ['Not now', undefined]) {
    const seen = await run(choice);
    assert.deepEqual(seen.calls, []);
    assert.match(seen.notice, /isn't connected to your FBN account/);
    assert.match(seen.notice, /fbn_upload\.py" login/);
  }
});

test('an Ask-mode login retries only the original reviewed file and fingerprint', async () => {
  const pending = { mode: 'ask', status: 'awaiting_decision', file: report, fingerprint,
    question: { field: 'share', question: 'Share?', answers: [{ label: 'Yes', value: 'upload' }, { label: 'No', value: 'decline' }] } };
  const unauthorized = { mode: 'ask', status: 'unauthorized', file: report, fingerprint };
  const seen = await run(['Yes', 'Connect in the browser'], 'already_connected', pending, unauthorized);
  assert.deepEqual(seen.calls, [`decide --file ${report} --field share --value upload --fingerprint ${fingerprint}`,
    'login --json', `retry ${report} --fingerprint ${fingerprint}`]);
  const replaced = await run(['Yes', 'Connect in the browser'], 'connected', pending,
    { ...unauthorized, fingerprint: 'c'.repeat(64), retry: true });
  assert.deepEqual(replaced.calls, seen.calls.slice(0, 1));
  assert.doesNotMatch(replaced.notice, /retry FILE|send /);
});
