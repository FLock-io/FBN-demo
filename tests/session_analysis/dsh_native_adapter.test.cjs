const test = require('node:test');
const assert = require('node:assert/strict');
const { mkdtempSync, writeFileSync, chmodSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join, resolve } = require('node:path');
const { pathToFileURL } = require('node:url');
const { randomUUID } = require('node:crypto');

let adapter;
let smoke;
test.before(async () => {
  adapter = await import(pathToFileURL(resolve('.dsh/extensions/fbn-session-analysis.ts')));
  smoke = await import(pathToFileURL(resolve('tests/session_analysis/fixtures/dsh_native_smoke_driver.mjs')));
});

test('smoke failure preserves public model status before feedback-count assertion', () => {
  assert.throws(() => smoke.checkOutcome('save', 0, { result: {
    kind: 'error', text: 'FBN analysis failed (model_access_denied).',
  } }, false), error => error.publicCode === 'model_access_denied');
  assert.throws(() => smoke.checkOutcome('save', 0, { result: {
    kind: 'error', text: 'FICTIONAL_PRIVATE_DIAGNOSTIC',
  } }, false), error => error.publicCode === 'native_command_failed' && !error.message.includes('PRIVATE_DIAGNOSTIC'));
});

const questions = [
  { field: 'will_use', question: 'Will I use this result?', answers: [true, false, null] },
  { field: 'happy_with_work', question: 'Was I happy with the work?', answers: ['positive', 'neutral', 'negative', null] },
  { field: 'worked_score', question: 'Did the result actually work?', answers: [1, 2, 3, 4, 5, null], scale: '1 = did not work, 5 = fully worked' },
];
const answer = { answers: [{ id: 'will_use', selected: ['Yes'] }, { id: 'happy_with_work', selected: ['Neutral'] }, { id: 'worked_score', selected: ['4'] }] };
const rootSignal = () => new AbortController().signal;

function host({ events, identity = 'fictional-native-dsh', origin } = {}) {
  const state = { disposed: 0, calls: 0, events: events ?? [
    { seq: 0, type: 'session/created', data: {} },
    { seq: 1, type: 'command/run', data: { commandId: 'fictional-command', name: 'fbn-session-analysis' } },
    { seq: 2, type: 'user/message', data: { text: 'must stay excluded' } },
  ] };
  const ctx = {
    sessionQuery: { async observeSession(id) {
      state.calls += 1;
      return { source: 'live', header: { id, origin, delegationDepth: 0 }, events: structuredClone(state.events),
        [Symbol.dispose]() { state.disposed += 1; } };
    } },
    userQuestions: { async ask() { return answer; } },
  };
  const invocation = { agent: { session: { id: identity, header: { origin } } }, commandId: 'fictional-command',
    rawInput: ' no-save', signal: rootSignal() };
  return { ctx, invocation, state };
}

test('capture binds exact native command and excludes later activity, with observation disposal', async () => {
  const { ctx, invocation, state } = host();
  const captured = await adapter.captureSource(ctx, invocation, invocation.signal);
  assert.equal(captured.session_id, invocation.agent.session.id);
  assert.equal(captured.completed_before, 1);
  assert.deepEqual(captured.snapshot.events, [{ seq: 0, type: 'session/created', data: {} }]);
  assert.equal(state.disposed, 1);
  state.events[0].data.secret = 'later mutation';
  assert.equal(captured.snapshot.events[0].data.secret, undefined);
});

test('capture rejects missing/mismatched/ambiguous command, broken sequence and delegated root', async () => {
  for (const transform of [
    state => { state.events[1].data.commandId = 'other-command'; },
    state => { state.events[1].data.name = 'other-command'; },
    state => { state.events[2] = { seq: 2, type: 'command/run', data: { commandId: 'fictional-command', name: 'fbn-session-analysis' } }; },
    state => { state.events[0].seq = 2; },
  ]) {
    const { ctx, invocation, state } = host(); transform(state);
    await assert.rejects(adapter.captureSource(ctx, invocation, invocation.signal));
    assert.equal(state.disposed, 1);
  }
  const { ctx, invocation } = host({ origin: 'subagent' });
  await assert.rejects(adapter.captureSource(ctx, invocation, invocation.signal));
});

test('one grouped form preserves rating order, typed answers and deliberate Skip', () => {
  const form = adapter.feedbackForm(questions);
  assert.deepEqual(form.map(q => q.id), ['will_use', 'happy_with_work', 'worked_score']);
  assert.deepEqual(form[2].options.map(q => q.label), ['1', '2', '3', '4', '5', 'Skip']);
  assert.deepEqual(adapter.feedbackAnswers(answer), { will_use: true, happy_with_work: 'neutral', worked_score: 4 });
  assert.equal(adapter.feedbackAnswers({ answers: form.map(q => ({ id: q.id, selected: ['Skip'] })) }), null);
  for (const invalid of [{ cancelled: true }, { answers: [] },
    { answers: answer.answers.map(a => ({ ...a, selected: [] })) },
    { answers: [answer.answers[0], answer.answers[0], answer.answers[2]] }]) {
    assert.throws(() => adapter.feedbackAnswers(invalid));
  }
  const reorderedKeys = questions.map(({ field, question, answers, scale }) => ({ answers, question, field, ...(scale ? { scale } : {}) }));
  assert.equal(adapter.feedbackForm(reorderedKeys).length, 3);
  assert.throws(() => adapter.feedbackForm([questions[2], questions[0], questions[1]]));
});

test('duplicate-run guard is reserved before observation awaits and released after failure', async () => {
  const { ctx, invocation } = host();
  const original = ctx.sessionQuery.observeSession;
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  ctx.sessionQuery.observeSession = async (...args) => { await gate; return original(...args); };
  const handler = adapter.createHandler(ctx, '/fictional', rootSignal(), async () => ({ status: 'deferred', error_code: 'fictional' }));
  const first = handler(invocation);
  const duplicate = await handler(invocation);
  assert.match(duplicate.text, /already running/);
  release(); await first;
  assert.doesNotMatch((await handler(invocation)).text, /already running/);
});

test('native handler uses same owner and reobserves original prefix before result', async () => {
  const { ctx, invocation, state } = host();
  let supplied;
  ctx.userQuestions.ask = async req => { supplied = req; return answer; };
  const bridge = async (_checkout, payload, ask, verify, signal) => {
    assert.deepEqual(payload.options, { no_save: true });
    assert.deepEqual(await ask(adapter.feedbackForm(questions), signal), answer);
    state.events.push({ seq: 3, type: 'command/done', data: { commandId: invocation.commandId } });
    assert.deepEqual(await verify(signal), payload.source);
    return { status: 'complete', submission: { work_usage: { total_tokens: 12, partial: true }, timing: { work_turns: 1 } }, saved_submission: null };
  };
  const result = await adapter.createHandler(ctx, '/fictional', rootSignal(), bridge)(invocation);
  assert.equal(result.kind, 'success');
  assert.match(result.text, /12 \(partial\)/);
  assert.match(result.text, /Preview only/);
  assert.equal(supplied.agent, invocation.agent);
  assert.equal(state.disposed, 2);
});

test('saved result preserves its full requested output location', async () => {
  const { ctx, invocation } = host();
  invocation.rawInput = ' /fictional/reports';
  const bridge = async (_checkout, payload) => {
    assert.deepEqual(payload.options, { output_directory: '/fictional/reports' });
    return { status: 'complete', submission: {}, saved_submission: '/fictional/reports/dsh-result.json' };
  };
  const result = await adapter.createHandler(ctx, '/fictional', rootSignal(), bridge)(invocation);
  assert.equal(result.kind, 'success');
  assert.ok(result.text.split('\n').includes('Saved restricted report: /fictional/reports/dsh-result.json'));
});

function childFixture(t, body) {
  const directory = mkdtempSync(join(tmpdir(), 'fbn-native-child-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const executable = join(directory, 'python');
  writeFileSync(executable, '#!/usr/bin/env python3\n' + body);
  chmodSync(executable, 0o700);
  return executable;
}

const protocolPrefix = `import sys,json\nrun=${JSON.stringify(randomUUID())}\nrequest=${JSON.stringify(randomUUID())}\ndef emit(event,payload):\n print(json.dumps(dict(protocol_version=1,run_id=run,event=event,payload=payload)),flush=True)\nbootstrap=json.loads(sys.stdin.readline())\nemit('started',{})\n`;

test('real child exchange binds typed feedback and fresh private source, then validates exit', async t => {
  const python = childFixture(t, protocolPrefix + `emit('feedback_required',dict(request_id=request,questions=${JSON.stringify(questions).replaceAll('true', 'True').replaceAll('false', 'False').replaceAll('null', 'None')},preview={}))\nanswer=json.loads(sys.stdin.readline())\nassert answer['payload']['answers']['worked_score']==4\nemit('verify_required',dict(request_id=request))\nverified=json.loads(sys.stdin.readline())\nassert verified['event']=='verify' and verified['payload']['source']['session_id']=='private-native-fixture'\nemit('completed',dict(status='complete',submission={},saved_submission=None))\n`);
  const result = await adapter.runBridge(tmpdir(), { source: {}, options: { no_save: true } },
    async () => answer, async () => ({ session_id: 'private-native-fixture' }), rootSignal(), { python });
  assert.equal(result.status, 'complete');
});

test('malformed output, duplicate starts, nonzero/missing final and early completion never succeed', async t => {
  for (const body of [
    "print('not-json',flush=True)",
    "emit('started',{})",
    "emit('completed',dict(status='complete',submission={}))",
    "emit('deferred',dict(status='deferred',error_code='feedback_required')); sys.exit(7)",
  ]) {
    const python = childFixture(t, protocolPrefix + body + '\n');
    await assert.rejects(adapter.runBridge(tmpdir(), { source: {}, options: {} }, async () => answer,
      async () => ({}), rootSignal(), { python }));
  }
});

test('dismissal closes input and preserves unpublished deferred result', async t => {
  const python = childFixture(t, protocolPrefix + `emit('feedback_required',dict(request_id=request,questions=${JSON.stringify(questions).replaceAll('true', 'True').replaceAll('false', 'False').replaceAll('null', 'None')},preview={}))\nassert sys.stdin.readline()==''\nemit('deferred',dict(status='deferred',error_code='feedback_required'))\nsys.exit(1)\n`);
  const result = await adapter.runBridge(tmpdir(), { source: {}, options: {} }, async () => { throw new Error('dismissed'); },
    async () => ({}), rootSignal(), { python });
  assert.equal(result.status, 'deferred');
  assert.equal(result.error_code, 'feedback_required');
});

test('host abort releases an uncooperative question wait and terminates its child', { timeout: 7000 }, async t => {
  const python = childFixture(t, protocolPrefix + `emit('feedback_required',dict(request_id=request,questions=${JSON.stringify(questions).replaceAll('true', 'True').replaceAll('false', 'False').replaceAll('null', 'None')},preview={}))\nimport time\ntime.sleep(60)\n`);
  const abort = new AbortController();
  let asked;
  const reached = new Promise(resolve => { asked = resolve; });
  const execution = adapter.runBridge(tmpdir(), { source: {}, options: {} }, () => {
    asked(); return new Promise(() => {});
  }, async () => ({}), abort.signal, { python });
  await reached;
  abort.abort();
  await assert.rejects(execution);
});

const shareQuestion = { field: 'share', question: 'Upload this summary to FBN?', detail: 'Restricted report only.',
  answers: [{ value: 'upload', label: 'Upload' }, { value: 'decline', label: "Don't upload" }] };
const awaiting = { mode: 'ask', fingerprint: 'a'.repeat(64), status: 'awaiting_decision', question: shareQuestion, file: '/fictional/reports/dsh.json' };

test('a saved result asks the upload question natively and applies only the explicit answer', async () => {
  const { ctx, invocation } = host();
  invocation.rawInput = '';
  const asked = [];
  ctx.userQuestions.ask = async req => { asked.push(req.questions); return { answers: [{ id: 'share', selected: ['Upload'] }] }; };
  const decided = [];
  const decide = async (_checkout, file, field, value, fingerprint) => { decided.push([file, field, value, fingerprint]); return { mode: 'ask', status: 'uploaded', receipt_id: 'cmfictional01' }; };
  const bridge = async () => ({ status: 'complete', submission: {}, saved_submission: awaiting.file, upload: awaiting });
  const result = await adapter.createHandler(ctx, '/fictional', rootSignal(), bridge, {}, decide)(invocation);
  assert.equal(result.kind, 'success');
  assert.deepEqual(asked, [[{ id: 'share', question: shareQuestion.question, detail: shareQuestion.detail,
    options: [{ label: 'Upload' }, { label: "Don't upload" }] }]]);
  assert.deepEqual(decided, [[awaiting.file, 'share', 'upload', awaiting.fingerprint]]);
  assert.ok(result.text.split('\n').includes('Uploaded to FBN (receipt cmfictional01).'));
});

test('missing or changed fingerprints stop a decision before prompting', async () => {
  const unexpected = () => assert.fail('unexpected choice or upload');
  assert.equal((await adapter.resolveUpload({ ...awaiting, fingerprint: undefined }, '/fictional',
    unexpected, unexpected, rootSignal())).status, 'invalid_upload_question');
  let prompts = 0;
  const ask = async () => { prompts++; return { answers: [{ id: 'share', selected: ['Upload'] }] }; };
  const next = async () => ({ ...awaiting, fingerprint: 'b'.repeat(64) });
  assert.equal((await adapter.resolveUpload(awaiting, '/fictional', ask, next, rootSignal())).status, 'invalid_upload_question');
  assert.equal(prompts, 1);
  assert.match(adapter.uploadLine({status: 'submission_changed'}), /Review it again/);
});

test('a dismissed or malformed upload answer sends nothing', async () => {
  for (const response of [{ answers: [] }, { answers: [{ id: 'share', selected: ['Maybe'] }] }, { answers: [{ id: 'other', selected: ['Upload'] }] }]) {
    const { ctx, invocation } = host();
    invocation.rawInput = '';
    ctx.userQuestions.ask = async () => response;
    const decided = [];
    const bridge = async () => ({ status: 'complete', submission: {}, saved_submission: awaiting.file, upload: awaiting });
    const result = await adapter.createHandler(ctx, '/fictional', rootSignal(), bridge, {}, async (...args) => { decided.push(args); return {}; })(invocation);
    assert.deepEqual(decided, []);
    assert.ok(result.text.includes('Not uploaded: the upload question was dismissed.'));
  }
  assert.throws(() => adapter.uploadForm({ ...shareQuestion, field: 'will_use' }), /invalid_upload_question/);
});

test('only the original fingerprint enables recovery advice after an unconfirmed send', async () => {
  const failure = { status: 'unexpected_response', confirmation: 'unconfirmed', retry: true,
    file: awaiting.file, fingerprint: awaiting.fingerprint };
  assert.ok(adapter.uploadLine(failure).includes(`upload retry FILE --fingerprint ${awaiting.fingerprint}`));
  for (const change of [{ fingerprint: undefined }, { fingerprint: 'bad' }, { retry: undefined }]) {
    assert.doesNotMatch(adapter.uploadLine({ ...failure, ...change }), /retry FILE|send FILE/);
  }
  const ask = async () => ({ answers: [{ id: 'share', selected: ['Upload'] }] });
  const changed = await adapter.resolveUpload(awaiting, '/fictional', ask,
    async () => ({ ...failure, fingerprint: 'b'.repeat(64) }), rootSignal());
  assert.match(adapter.uploadLine(changed), /unconfirmed/);
  assert.doesNotMatch(adapter.uploadLine(changed), /retry FILE|send FILE/);
  for (const status of ['declined', 'submission_changed', 'upload_mode_changed']) {
    assert.doesNotMatch(adapter.uploadLine({ ...awaiting, status, retry: true }), /retry FILE|send FILE/);
  }
  assert.match(adapter.uploadLine({ status: 'upload_mode_changed' }), /upload setting changed/i);
});
