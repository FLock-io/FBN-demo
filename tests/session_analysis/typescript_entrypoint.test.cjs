const test = require('node:test');
const assert = require('node:assert/strict');
const {spawn, execFileSync} = require('node:child_process');
const {mkdtempSync, writeFileSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join, resolve} = require('node:path');

const entry = resolve(__dirname, '../../.codex/extensions/fbn-session-analysis.ts');
const python = process.env.FBN_TEST_PYTHON || 'python3';

function run(args, input = '', env = process.env) {
  const child = spawn(process.execPath, ['--experimental-strip-types', entry, ...args], {stdio: ['pipe', 'pipe', 'pipe'], env});
  let stdout = '', stderr = '';
  child.stdout.on('data', value => { stdout += value; });
  child.stderr.on('data', value => { stderr += value; });
  child.stdin.end(input);
  return new Promise((resolve, reject) => {
    child.once('error', reject);
    child.once('close', (code, signal) => resolve({code, signal, stdout, stderr}));
  });
}

test('TypeScript launcher preserves protocol bytes and drains output at EOF', {timeout: 10000}, async () => {
  const folder = mkdtempSync(join(tmpdir(), 'fbn-ts-pipes-'));
  try {
    const script = join(folder, 'echo.py');
    writeFileSync(script, 'import sys\nsys.stdout.buffer.write(sys.stdin.buffer.read())\nsys.stdout.buffer.flush()\nraise SystemExit(7)\n');
    const input = '{"id":8,"_meta":{"threadId":"fictional-thread","callId":"fictional-call"}}\n{"method":"elicitation/create","text":"测试"}\n';
    const result = await run(['--python', python, '--python-arg=-B', `--python-arg=${script}`], input);
    assert.equal(result.code, 7);
    assert.equal(result.stdout, input);
    assert.equal(result.stderr, '');
  } finally { rmSync(folder, {recursive: true, force: true}); }
});

test('TypeScript launcher rejects unknown startup options and hides spawn diagnostics', {timeout: 10000}, async () => {
  const invalid = await run(['--source-session', 'fictional']);
  assert.equal(invalid.code, 2);
  assert.equal(invalid.stdout, '');
  assert.equal(invalid.stderr, 'FBN: launcher_configuration_failed\n');
  const unavailable = await run(['--python', '/fictional/missing-python-executable']);
  assert.equal(unavailable.code, 1);
  assert.equal(unavailable.stdout, '');
  assert.equal(unavailable.stderr, 'FBN: python_backend_unavailable\n');
});

test('TypeScript launcher sends EOF before exiting on host termination so backend cleans its child', {timeout: 15000}, async () => {
  const folder = mkdtempSync(join(tmpdir(), 'fbn-ts-shutdown-'));
  let child, backendChild;
  try {
    const script = join(folder, 'owned.py');
    writeFileSync(script, `import json,subprocess,sys\np=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],start_new_session=True)\nprint(json.dumps({'pid':p.pid}),flush=True)\nsys.stdin.buffer.read()\np.terminate()\np.wait(timeout=3)\nprint('cleaned',flush=True)\n`);
    child = spawn(process.execPath, ['--experimental-strip-types', entry, '--python', python,
      '--python-arg=-B', `--python-arg=${script}`], {stdio: ['pipe', 'pipe', 'pipe']});
    let output = '', errors = '';
    child.stderr.on('data', value => { errors += value; });
    const ready = new Promise((resolve, reject) => {
      child.once('error', reject);
      child.stdout.on('data', value => {
        output += value;
        if (output.includes('\n') && backendChild === undefined) {
          backendChild = JSON.parse(output.split('\n')[0]).pid;
          resolve();
        }
      });
    });
    const closed = new Promise(resolve => child.once('close', (code, signal) => resolve({code, signal})));
    await ready;
    child.kill('SIGTERM');
    const result = await closed;
    assert.equal(result.code, 143);
    assert.match(output, /cleaned\n$/);
    assert.equal(errors, '');
    assert.throws(() => process.kill(backendChild, 0), {code: 'ESRCH'});
  } finally {
    if (child && child.exitCode === null) child.kill('SIGKILL');
    if (backendChild) { try { process.kill(backendChild, 'SIGKILL'); } catch {} }
    rmSync(folder, {recursive: true, force: true});
  }
});

test('TypeScript launcher stops separately grouped evaluator when backend ignores shutdown', {timeout: 20000}, async () => {
  const folder = mkdtempSync(join(tmpdir(), 'fbn-ts-forced-shutdown-'));
  let child, backendChild;
  try {
    const script = join(folder, 'unresponsive.py');
    writeFileSync(script, `import json,os,signal,subprocess,sys,time\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\np=subprocess.Popen([sys.executable,'-c','import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)'],start_new_session=True)\nsignal.signal(signal.SIGCHLD,lambda *_:os.waitpid(-1,os.WNOHANG))\nprint(json.dumps({'pid':p.pid}),flush=True)\nwhile True: time.sleep(1)\n`);
    child = spawn(process.execPath, ['--experimental-strip-types', entry, '--python', python,
      '--python-arg=-B', `--python-arg=${script}`], {stdio: ['pipe', 'pipe', 'pipe']});
    let output = '';
    const ready = new Promise((resolve, reject) => {
      child.once('error', reject);
      child.stdout.on('data', value => {
        output += value;
        if (output.includes('\n') && backendChild === undefined) {
          backendChild = JSON.parse(output.split('\n')[0]).pid;
          resolve();
        }
      });
    });
    const closed = new Promise(resolve => child.once('close', (code, signal) => resolve({code, signal})));
    await ready;
    child.kill('SIGTERM');
    const result = await closed;
    assert.equal(result.code, 143);
    // A killed descendant may await the system reaper after its parent dies.
    // It must be absent or already a zombie, never executing the evaluator.
    let state = '';
    try { state = execFileSync('ps', ['-o', 'stat=', '-p', String(backendChild)], {encoding: 'utf8'}).trim(); } catch {}
    assert.ok(state === '' || state.startsWith('Z'), 'detached evaluator is still executing');
  } finally {
    if (child && child.exitCode === null) child.kill('SIGKILL');
    if (backendChild) { try { process.kill(backendChild, 'SIGKILL'); } catch {} }
    rmSync(folder, {recursive: true, force: true});
  }
});

test('process inspection denial produces only a public diagnostic and bounded backend exit', {timeout: 15000}, async () => {
  const folder = mkdtempSync(join(tmpdir(), 'fbn-ts-no-inspection-'));
  try {
    const executable = execFileSync(python, ['-c', 'import sys;print(sys.executable)'], {encoding: 'utf8'}).trim();
    const script = join(folder, 'unresponsive.py');
    writeFileSync(script, 'import signal,time\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\nwhile True: time.sleep(1)\n');
    const result = await run(['--python', executable, '--python-arg=-B', `--python-arg=${script}`], '', {...process.env, PATH: folder});
    assert.equal(result.code, 1);
    assert.equal(result.stdout, '');
    assert.equal(result.stderr, 'FBN: forced_process_inspection_unavailable\n');
  } finally { rmSync(folder, {recursive: true, force: true}); }
});
