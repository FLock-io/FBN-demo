const assert = require('node:assert/strict');
const { mkdtemp, mkdir, rm, writeFile } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { test } = require('node:test');

const plugin = import('../../.dsh/plugins/fbn-session-analysis/index.mjs');
const questions = [
  { field: 'will_use', question: 'Will I use this result?' },
  { field: 'happy_with_work', question: 'Was I happy with the work?' },
  { field: 'worked_score', question: 'Did the result work?', scale: '1–5' },
];

function fixture() {
  const closed = [
    { seq: 0, type: 'turn/start', data: { turn: 0 } },
    { seq: 1, type: 'user/message', data: { message: 'Older mention of session-b' } },
    { seq: 2, type: 'turn/end', data: { turn: 0 } },
  ];
  const events = [...closed,
    { seq: 3, type: 'command/run', data: { commandId: 'exact-command', name: 'fbn-summary' } },
    { seq: 4, type: 'turn/start', data: { turn: 1 } },
    { seq: 5, type: 'command/run', data: { commandId: 'later-command', name: 'fbn-summary' } },
  ];
  const agent = { session: { id: 'session-a' } };
  const invocation = { agent, commandId: 'exact-command', rawInput: '', signal: new AbortController().signal };
  return { closed, events, agent, invocation };
}

test('native command uses the invoking session and its recorded command boundary', async () => {
  const { createHandler } = await plugin;
  const { closed, events, agent, invocation } = fixture();
  let released = false;
  const ctx = {
    sessionQuery: {
      observeSession(id, { signal, projectionMode }) {
        assert.equal(id, agent.session.id);
        assert.equal(signal.aborted, false);
        assert.equal(projectionMode, 'none');
        return {
          source: 'live', header: { id }, events, cursor: events.length - 1,
          [Symbol.dispose]() { released = true; },
        };
      },
    },
    userQuestions: {
      ask(request) {
        assert.equal(request.agent, agent);
        assert.equal(request.signal, invocation.signal);
        return { answers: [] };
      },
    },
  };
  const handler = createHandler(ctx, '/checkout', new AbortController().signal, async (checkout, request, ask) => {
    assert.equal(released, true);
    assert.equal(checkout, '/checkout');
    assert.deepEqual(request, {
      session_id: agent.session.id,
      snapshot: { session_id: agent.session.id, events: closed },
      completed_before: closed.length,
      output_directory: '/choose a directory',
    });
    assert.deepEqual(await ask([], invocation.signal), { answers: [] });
    return {
      status: 'complete',
      submission: {
        work_usage: { total_tokens: 90, partial: true },
        timing: { work_turns: 1 },
        analytics: {
          classification: { primary_category: 'development', difficulty: 'routine' },
          outcomes: { task_success: { label: 'succeeded' } },
        },
        provenance: { evaluator: { model: 'deepseek-v4.1-flash' } },
        human_feedback: null,
        work_setup: [{ model: 'deepseek-flash' }],
      },
      saved_submission: '/choose a directory/restricted.json',
    };
  });
  const result = await handler({ ...invocation, rawInput: '--output-directory /choose a directory' });
  assert.equal(result.kind, 'success');
  assert.match(result.text, /90 \(partial\)/);
  assert.match(result.text, /restricted\.json in the requested directory/);
  assert.doesNotMatch(result.text, /session-a|session-b|Older mention|choose a directory/);
});

test('native command defers a wrong session or a missing command boundary and rejects a model-supplied session ID', async () => {
  const { createHandler } = await plugin;
  const { events, invocation } = fixture();
  for (const opts of [
    { source: 'live', header: { id: 'session-b' }, events },
    { source: 'prepared', header: { id: 'session-a' }, events },
    { source: 'live', header: { id: 'session-a', origin: 'subagent' }, events },
    { source: 'live', header: { id: 'session-a' }, events: events.slice(0, 3) },
  ]) {
    let released = false;
    const ctx = { sessionQuery: { observeSession: () => ({
      ...opts, cursor: opts.events.length - 1, [Symbol.dispose]() { released = true; },
    }) } };
    const handler = createHandler(ctx, '/checkout', new AbortController().signal, () => assert.fail('bridge ran'));
    const result = await handler(invocation);
    assert.equal(result.kind, 'error');
    assert.match(result.text, /deferred/);
    assert.equal(released, true);
    assert.doesNotMatch(result.text, /session-b/);
  }
  const handler = createHandler({}, '/checkout', new AbortController().signal, () => assert.fail('bridge ran'));
  assert.match((await handler({ ...invocation, rawInput: 'session-b' })).text, /Usage:/);
});

async function mockBridge(t) {
  const checkout = await mkdtemp(join(tmpdir(), 'fbn-dsh-test-'));
  t.after(() => rm(checkout, { recursive: true, force: true }));
  await mkdir(join(checkout, 'fbn', 'session_analysis'), { recursive: true });
  await writeFile(join(checkout, 'fbn', 'session_analysis', 'dsh_desktop.py'), `
import json
import sys

request = json.loads(sys.stdin.readline())
assert request['session_id'] == 'session-a'
if request.get('oversized'):
    print('x' * (1024 * 1024 + 1), flush=True)
    raise SystemExit
if request.get('failed'):
    print("private stderr marker", file=sys.stderr)
    print(json.dumps(dict(event='result', status='failed', error_code='source_error')), flush=True)
    raise SystemExit(1)
print(json.dumps(dict(event='feedback', questions=${JSON.stringify(questions)})), flush=True)
answer = sys.stdin.readline()
if not answer:
    print(json.dumps(dict(event='result', status='deferred', error_code='feedback_required')), flush=True)
    raise SystemExit(1)
else:
    print(json.dumps(dict(event='result', status='complete', submission=dict(human_feedback=json.loads(answer)))), flush=True)
`);
  return checkout;
}

test('bridge sends the three questions and routes typed answers or explicit skips', async t => {
  const { runBridge } = await plugin;
  const checkout = await mockBridge(t);
  const makeResponse = (selected) => ({ answers: questions.map(({ field }, index) => ({ id: field, selected: selected[index] })) });
  const mixed = await runBridge(checkout, { session_id: 'session-a' }, (form, signal) => {
    assert.equal(signal.aborted, false);
    assert.deepEqual(form.map(question => question.id), questions.map(question => question.field));
    assert.deepEqual(form[0].options, [{ label: 'Yes' }, { label: 'No' }]);
    assert.equal(form[2].detail, '1–5');
    return makeResponse([['Yes'], [], ['5']]);
  }, new AbortController().signal);
  assert.deepEqual(mixed.submission.human_feedback, { will_use: true, happy_with_work: null, worked_score: 5 });
  const skipped = await runBridge(checkout, { session_id: 'session-a' }, () => makeResponse([[], [], []]),
    new AbortController().signal);
  assert.equal(skipped.status, 'complete');
  assert.equal(skipped.submission.human_feedback, null);
});

test('bridge closes feedback on dismissal, propagates cancellation, and bounds diagnostics', async t => {
  const { runBridge } = await plugin;
  const checkout = await mockBridge(t);
  const never = () => assert.fail('feedback should not appear');
  const signal = new AbortController().signal;
  const request = { session_id: 'session-a' };
  const dismissed = await runBridge(checkout, request, () => { throw new Error('user dismissed'); }, signal);
  assert.equal(dismissed.status, 'deferred');
  const failed = await runBridge(checkout, { ...request, failed: true }, never, signal);
  assert.deepEqual(failed, { event: 'result', status: 'failed', error_code: 'source_error' });
  await assert.rejects(runBridge(checkout, { ...request, oversized: true }, never, signal), /size limit/);
  const active = new AbortController();
  await assert.rejects(runBridge(checkout, request, (_questions, questionSignal) => {
    active.abort();
    assert.equal(questionSignal.aborted, true);
    questionSignal.throwIfAborted();
  }, active.signal), { name: 'AbortError' });
});

test('plugin registers a human command without persisting command arguments', async () => {
  const { apply } = await plugin;
  let definition;
  let dispose;
  let unregistered = false;
  const ctx = {
    effect(mount) { dispose = mount(); },
    commands: {
      register(command) {
        definition = command;
        return () => { unregistered = true; };
      },
    },
  };
  assert.throws(() => apply(ctx, { checkout: 'relative' }), /absolute path/);
  apply(ctx);
  assert.equal(definition.name, 'fbn-summary');
  assert.equal(definition.recordInput, false);
  assert.equal(typeof definition.handler, 'function');
  dispose();
  assert.equal(unregistered, true);
  assert.match((await definition.handler(fixture().invocation)).text, /cancelled/);
});
