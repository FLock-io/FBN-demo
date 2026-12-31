// ## Glossary
// FBN: FLock Benchmark Network. DSH: DeepSeek Harness Desktop, this plugin's host.
// Native invocation: the host-owned command and receiving conversation.
// Runner: the shared Python analysis process. Protocol: its validated JSON message exchange.
// Fingerprint: a value that identifies the exact report covered by an upload choice.
// Restricted result: the permitted report, excluding private source content.
// Upload block: the runner's statement of what happens to a saved report next. Upload decision:
// one explicit answer to its question, applied by the shared Python upload command.
import type { ChildProcessByStdio } from 'node:child_process'
import type { Readable, Writable } from 'node:stream'

type RunnerChild = ChildProcessByStdio<Writable, Readable, null>
type JsonObject = Record<string, any>
type SaveOptions = { no_save?: boolean; output_directory?: string }
type Configuration = { checkout?: string; python?: string }
type NativeEvent = { seq: number; type: string; data?: JsonObject }
type NativeInvocation = {
  agent: { session?: { id?: string; header?: { origin?: string } } }
  commandId: string; rawInput: string; signal: AbortSignal
}
type FrozenSource = { session_id: string; snapshot: { session_id: string; events: NativeEvent[] };
  completed_before: number; adapter_identity: string }
type Question = { field: string; question: string; answers: unknown[]; scale?: string }
type NativeQuestion = { id: string; question: string; detail?: string; options: { label: string }[] }
type NativeResult = { kind: 'success' | 'error'; text: string }
interface HostContext {
  sessionQuery: { observeSession(id: string, options: {signal: AbortSignal; projectionMode: string}): Promise<{
    source: string; header: {id: string; origin?: string; delegationDepth?: number};
    events: NativeEvent[]; [Symbol.dispose](): void }> }
  userQuestions: { ask(request: {questions: NativeQuestion[]; agent: NativeInvocation['agent']; signal: AbortSignal}): Promise<JsonObject> }
  commands: { register(command: {name: string; description: string; recordInput: boolean;
    input: {hint: string}; handler: (invocation: NativeInvocation) => Promise<NativeResult>}): () => void }
  effect(factory: () => () => Promise<void>, label: string): void
}
type UploadQuestion = { field: string; question: string; detail?: string; answers: { value: string; label: string }[] }
type Decide = (checkout: string, file: string, field: string, value: string, fingerprint: string, signal: AbortSignal,
  config?: Configuration) => Promise<JsonObject>
type Bridge = (checkout: string, payload: JsonObject,
  ask: (questions: NativeQuestion[], signal: AbortSignal) => Promise<JsonObject>,
  verify: (signal: AbortSignal) => Promise<FrozenSource>, signal: AbortSignal,
  config?: Configuration) => Promise<JsonObject>

import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, readFileSync } from 'node:fs'
import { isAbsolute, join } from 'node:path'

const DEFAULT_PYTHON = process.platform === 'win32' ? 'python' : 'python3'
import { fileURLToPath } from 'node:url'

export const name = 'fbn-session-analysis'
export const inject = ['commands', 'sessionQuery', 'userQuestions']
export const COMMAND = 'fbn-session-analysis'
export const ADAPTER_IDENTITY = `dsh-native-1:${createHash('sha256').update(readFileSync(fileURLToPath(import.meta.url))).digest('hex')}`

const CHECKOUT = fileURLToPath(new URL('../../', import.meta.url))
const MAX_REQUEST = 64 * 1024 * 1024
const MAX_RESPONSE = 2 * 1024 * 1024
const MAX_EVENTS = 100_000
const RUN_TIMEOUT = 35 * 60 * 1000
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
const CHOICES: Record<string, Map<string, boolean | string | number | null>> = {
  will_use: new Map<string, boolean | string | number | null>([['Yes', true], ['No', false], ['Skip', null]]),
  happy_with_work: new Map<string, boolean | string | number | null>([['Positive', 'positive'], ['Neutral', 'neutral'], ['Negative', 'negative'], ['Skip', null]]),
  worked_score: new Map<string, boolean | string | number | null>([...Array.from({ length: 5 }, (_, index): [string, number] => [String(index + 1), index + 1]), ['Skip', null]]),
}
const STAGES = ['capture', 'narrative_evidence', 'assessment', 'submission', 'feedback', 'publication']
const UPLOAD_QUESTIONS = new Set(['awaiting_decision', 'setup_required'])
const UPLOAD_FIELDS = new Set(['share', 'upload_mode'])

class AdapterError extends Error {
  code: string
  constructor(code: string) { super(code); this.code = code }
}

function exact(value: unknown, fields: string[]): value is JsonObject {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    && Object.keys(value).sort().join(',') === [...fields].sort().join(',')
}

export function parseOptions(raw: string): SaveOptions {
  if (typeof raw !== 'string') throw new AdapterError('invalid_arguments')
  const option = raw.trim()
  if (!option) return {}
  if (option === 'no-save' || option === '--preview') return { no_save: true }
  const directory = /^--output-directory[ \t]+([^\r\n\x00]+)$/.exec(option)?.[1]
    ?? (isAbsolute(option) && !/[\r\n\x00]/.test(option) ? option : undefined)
  if (directory && isAbsolute(directory)) return { output_directory: directory }
  throw new AdapterError('invalid_arguments')
}

export async function captureSource(ctx: HostContext, invocation: NativeInvocation, signal: AbortSignal): Promise<FrozenSource> {
  const identity = invocation.agent?.session?.id
  if (typeof identity !== 'string' || !identity || typeof invocation.commandId !== 'string'
      || !invocation.commandId || invocation.agent?.session?.header?.origin === 'subagent') {
    throw new AdapterError('dsh_session_context_required')
  }
  signal.throwIfAborted()
  const observation = await ctx.sessionQuery.observeSession(identity, { signal, projectionMode: 'none' })
  try {
    if (observation.source !== 'live' || observation.header.id !== identity
        || observation.header.origin === 'subagent' || (observation.header.delegationDepth ?? 0) > 0) {
      throw new AdapterError('dsh_session_mismatch')
    }
    const events = observation.events
    if (!Array.isArray(events) || events.length > MAX_EVENTS) throw new AdapterError('source_too_large')
    let boundary: number | undefined
    for (const [index, event] of events.entries()) {
      if (!event || event.seq !== index || typeof event.type !== 'string') {
        throw new AdapterError('malformed_source_records')
      }
      if (event.type === 'command/run' && event.data?.commandId === invocation.commandId) {
        if (boundary !== undefined || event.data.name !== COMMAND) throw new AdapterError('dsh_command_boundary_ambiguous')
        boundary = index
      }
    }
    if (boundary === undefined) throw new AdapterError('dsh_command_boundary_unavailable')
    return { session_id: identity, snapshot: { session_id: identity, events: structuredClone(events.slice(0, boundary)) },
      completed_before: boundary, adapter_identity: ADAPTER_IDENTITY }
  } finally {
    observation[Symbol.dispose]()
  }
}

export function feedbackForm(questions: Question[]): NativeQuestion[] {
  if (!Array.isArray(questions) || questions.length !== 3 || questions.some((question, index) => {
    const field = Object.keys(CHOICES)[index]
    return !question || typeof question !== 'object' || question.field !== field
      || Object.keys(question).some(key => !['field', 'question', 'answers', 'scale'].includes(key))
      || typeof question.question !== 'string' || !question.question || question.question.length > 1000
      || question.scale !== undefined && (typeof question.scale !== 'string' || question.scale.length > 1000)
      || JSON.stringify(question.answers) !== JSON.stringify([...CHOICES[field].values()])
  })) throw new AdapterError('invalid_feedback_questions')
  return questions.map(({ field, question, scale }) => ({
    id: field, question, ...(scale ? { detail: scale } : {}),
    options: [...CHOICES[field].keys()].map(label => ({ label })),
  }))
}

export function feedbackAnswers(response: JsonObject): JsonObject | null {
  if (!exact(response, ['answers']) || !Array.isArray(response.answers) || response.answers.length !== 3) {
    throw new AdapterError('feedback_required')
  }
  const answers: JsonObject = {}
  for (const answer of response.answers) {
    if (!answer || typeof answer !== 'object' || Array.isArray(answer)
        || Object.keys(answer).some(key => !['id', 'selected', 'custom'].includes(key))
        || !Object.hasOwn(CHOICES, answer.id) || Object.hasOwn(answers, answer.id)
        || !Array.isArray(answer.selected) || answer.selected.length !== 1
        || answer.custom !== undefined && answer.custom !== '') throw new AdapterError('feedback_required')
    const choices = CHOICES[answer.id]
    if (!choices.has(answer.selected[0])) throw new AdapterError('invalid_feedback')
    answers[answer.id] = choices.get(answer.selected[0])
  }
  return Object.values(answers).every(value => value === null) ? null : answers
}

export function uploadForm(question: unknown): NativeQuestion[] {
  const value = question as UploadQuestion
  if (!value || typeof value !== 'object' || !UPLOAD_FIELDS.has(value.field) || typeof value.question !== 'string'
      || !Array.isArray(value.answers) || value.answers.length < 2 || value.answers.length > 4
      || value.answers.some(answer => !answer || typeof answer.value !== 'string' || typeof answer.label !== 'string')) {
    throw new AdapterError('invalid_upload_question')
  }
  return [{ id: value.field, question: value.question, ...(typeof value.detail === 'string' ? { detail: value.detail } : {}),
    options: value.answers.map(answer => ({ label: answer.label })) }]
}

export function uploadAnswer(question: UploadQuestion, response: JsonObject): string | null {
  // Only one listed option, explicitly selected, is an answer. Anything else sends nothing.
  if (!exact(response, ['answers']) || !Array.isArray(response.answers) || response.answers.length !== 1) return null
  const [answer] = response.answers
  if (!answer || typeof answer !== 'object' || answer.id !== question.field || !Array.isArray(answer.selected)
      || answer.selected.length !== 1 || answer.custom !== undefined && answer.custom !== '') return null
  return question.answers.find(option => option.label === answer.selected[0])?.value ?? null
}

function runtimeDirectory(checkout: string): string {
  return existsSync(join(checkout, 'fbn', 'session_analysis', 'dsh_adapter.py')) ? checkout
    : existsSync(join(checkout, 'scripts', 'fbn', 'session_analysis', 'dsh_adapter.py')) ? join(checkout, 'scripts')
      : checkout
}

export async function runDecide(checkout: string, file: string, field: string, value: string, fingerprint: string, signal: AbortSignal, config: Configuration = {}): Promise<JsonObject> {
  signal.throwIfAborted()
  const child = spawn(config.python ?? process.env.FBN_PYTHON ?? DEFAULT_PYTHON,
    ['-B', '-m', 'fbn.session_analysis.upload_cli', 'decide', '--file', file, '--field', field, '--value', value, '--fingerprint', fingerprint],
    { cwd: runtimeDirectory(checkout), stdio: ['ignore', 'pipe', 'ignore'] })
  const stop = () => { try { child.kill('SIGTERM') } catch { /* Already settled. */ } }
  signal.addEventListener('abort', stop, { once: true })
  try {
    let output = Buffer.alloc(0)
    for await (const chunk of child.stdout) {
      output = Buffer.concat([output, chunk])
      if (output.length > MAX_RESPONSE) throw new AdapterError('protocol_message_too_large')
    }
    await new Promise(resolve => { if (child.exitCode !== null || child.signalCode !== null) resolve(null); else child.once('close', resolve) })
    const lines = output.toString('utf8').trim().split('\n')
    const last = JSON.parse(lines[lines.length - 1] || 'null')
    return last && typeof last === 'object' && typeof last.status === 'string' ? last : { status: 'upload_command_failed' }
  } catch (error) {
    if (signal.aborted) throw error
    return { status: 'upload_command_failed' }
  } finally {
    signal.removeEventListener('abort', stop)
  }
}

export async function resolveUpload(upload: JsonObject | undefined, checkout: string,
  ask: (questions: NativeQuestion[], signal: AbortSignal) => Promise<JsonObject>, decide: Decide,
  signal: AbortSignal, config: Configuration = {}): Promise<JsonObject | undefined> {
  const fingerprint = upload?.fingerprint
  // At most the mode question, then the share question. Dismissal sends nothing.
  for (let step = 0; step < 3 && upload && UPLOAD_QUESTIONS.has(upload.status); step++) {
    if (typeof upload.file !== 'string' || typeof fingerprint !== 'string' || !/^[a-f0-9]{64}$/.test(fingerprint)
        || upload.fingerprint !== fingerprint) return { status: 'invalid_upload_question' }
    const question = upload.question as UploadQuestion
    let response: JsonObject
    try {
      const form = uploadForm(question)
      response = await waitForHost(() => ask(form, signal), signal)
    } catch (error) {
      if (error instanceof AdapterError) return { status: error.code }
      return { status: 'no_answer' }
    }
    const value = uploadAnswer(question, response)
    if (value === null) return { status: 'no_answer' }
    upload = await decide(checkout, upload.file, question.field, value, fingerprint, signal, config)
  }
  // Keep any receipt, but never suggest retrying with a replacement fingerprint.
  if (upload?.retry && upload.fingerprint !== fingerprint) return { ...upload, retry: undefined }
  return upload
}

export function uploadLine(upload: JsonObject | undefined): string | undefined {
  if (!upload || typeof upload.status !== 'string') return undefined
  const code = /^[a-z][a-z0-9_]{0,80}$/.test(upload.status) ? upload.status : 'unknown'
  const retry = upload.retry && typeof upload.file === 'string' && upload.file
    && typeof upload.fingerprint === 'string' && /^[a-f0-9]{64}$/.test(upload.fingerprint)
    ? ` To retry the same report, replace FILE with the quoted saved path in \`python3 -m fbn upload retry FILE --fingerprint ${upload.fingerprint}\`.` : ''
  const historyWarning = upload.history_status === 'not_recorded'
    ? ' Local upload history could not be recorded; preserve the receipt and saved report.' + retry : ''
  if (upload.confirmation === 'unconfirmed') return `Upload unconfirmed (${code}).${retry}`
  if (code === 'upload_history_permission_denied') return `Not sent: local upload history is not writable.${retry}`
  switch (code) {
    case 'uploaded': return `Uploaded to FBN${typeof upload.receipt_id === 'string' && /^[A-Za-z0-9_-]{1,100}$/.test(upload.receipt_id) ? ` (receipt ${upload.receipt_id})` : ''}.${historyWarning}`
    case 'duplicate': return 'Already uploaded to FBN.' + historyWarning
    case 'declined': return 'Not uploaded: you chose not to upload this report.'
    case 'off': return upload.mode === 'never' ? 'Uploads are off (mode: never).' : undefined
    case 'not_saved': return undefined
    case 'upload_mode_changed': return 'Not uploaded. The upload setting changed. Review your settings and the report again.'
    case 'submission_changed': return 'Not uploaded. The saved report changed. Review it again before sharing.'
    case 'invalid_upload_question': return 'Not uploaded. The upload question was incomplete. Review the report again.'
    case 'no_answer': return 'Not uploaded: the upload question was dismissed.'
    case 'setup_incomplete':
    case 'unauthorized':
      return 'Not uploaded: run `python3 -m fbn login` in your own terminal to connect your account in the browser (never paste a key into a chat).'
    default: return `Not uploaded (${code}).${retry}`
  }
}

async function* receive(child: RunnerChild): AsyncGenerator<JsonObject> {
  let buffer = Buffer.alloc(0)
  for await (const chunk of child.stdout) {
    buffer = Buffer.concat([buffer, chunk])
    if (buffer.length > MAX_RESPONSE) throw new AdapterError('protocol_message_too_large')
    let newline
    while ((newline = buffer.indexOf(10)) !== -1) {
      const line = buffer.subarray(0, newline)
      buffer = buffer.subarray(newline + 1)
      if (!line.length) throw new AdapterError('invalid_protocol_message')
      try { yield JSON.parse(line.toString('utf8')) } catch (error) {
        if (error instanceof SyntaxError) throw new AdapterError('invalid_protocol_message')
        throw error
      }
    }
  }
  if (buffer.length) throw new AdapterError('incomplete_protocol_message')
}

function send(child: RunnerChild, message: JsonObject) {
  const line = JSON.stringify(message) + '\n'
  if (Buffer.byteLength(line) > MAX_REQUEST) throw new AdapterError('source_too_large')
  child.stdin.write(line)
}

function stopChild(child: RunnerChild, force = false) {
  if (child.exitCode !== null || child.signalCode !== null) return
  try {
    if (process.platform !== 'win32' && child.pid) process.kill(-child.pid, force ? 'SIGKILL' : 'SIGTERM')
    else child.kill(force ? 'SIGKILL' : 'SIGTERM')
  } catch { /* An already settled child needs no cleanup. */ }
}

function waitForHost<T>(action: () => Promise<T>, signal: AbortSignal): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const abort = () => reject(signal.reason ?? new AdapterError('cancelled'))
    if (signal.aborted) { abort(); return }
    signal.addEventListener('abort', abort, { once: true })
    Promise.resolve().then(action).then(
      value => { signal.removeEventListener('abort', abort); resolve(value) },
      error => { signal.removeEventListener('abort', abort); reject(error) },
    )
  })
}

export async function runBridge(checkout: string, payload: JsonObject, ask: Parameters<Bridge>[2], verify: Parameters<Bridge>[3], signal: AbortSignal, config: Configuration = {}): Promise<JsonObject> {
  signal.throwIfAborted()
  const runtime = runtimeDirectory(checkout)
  const child = spawn(config.python ?? process.env.FBN_PYTHON ?? DEFAULT_PYTHON, ['-B', '-m', 'fbn.session_analysis.dsh_adapter'], {
    cwd: runtime, stdio: ['pipe', 'pipe', 'ignore'], detached: process.platform !== 'win32',
  })
  const feedbackLife = new AbortController()
  const childSignal = AbortSignal.any([signal, feedbackLife.signal])
  let spawnFailed = false
  const closed = new Promise<number | null>(resolve => {
    child.once('close', (code) => { feedbackLife.abort(); resolve(code) })
    child.once('error', () => { spawnFailed = true; feedbackLife.abort(); resolve(null) })
  })
  child.stdin.on('error', () => {})
  let runId: string | undefined, terminal: JsonObject | undefined, feedbackId: string | undefined
  let started = false, verified = false, answered = false
  let cancelTimer: ReturnType<typeof setTimeout> | undefined
  const cancel = () => {
    if (runId) {
      try { send(child, { protocol_version: 1, run_id: runId, event: 'cancel', payload: {} }) } catch {}
    }
    cancelTimer ??= setTimeout(() => stopChild(child, true), 1500)
    cancelTimer.unref()
  }
  signal.addEventListener('abort', cancel, { once: true })
  try {
    send(child, { protocol_version: 1, event: 'start', payload })
    for await (const message of receive(child)) {
      if (!exact(message, ['protocol_version', 'run_id', 'event', 'payload']) || message.protocol_version !== 1
          || typeof message.run_id !== 'string' || !UUID.test(message.run_id)
          || typeof message.event !== 'string' || !message.payload || typeof message.payload !== 'object'
          || Array.isArray(message.payload) || terminal || runId && runId !== message.run_id) {
        throw new AdapterError('invalid_protocol_message')
      }
      if (!runId) {
        if (message.event !== 'started' && !['failed', 'deferred'].includes(message.event)) throw new AdapterError('invalid_protocol_order')
        runId = message.run_id
      }
      if (message.event === 'started') {
        if (started || Object.keys(message.payload).length) throw new AdapterError('invalid_protocol_order')
        started = true
        continue
      }
      if (message.event === 'progress') {
        if (!started || !exact(message.payload, ['stage']) || !STAGES.includes(message.payload.stage)) {
          throw new AdapterError('invalid_protocol_order')
        }
        continue
      }
      if (message.event === 'feedback_required') {
        if (!started || feedbackId || !exact(message.payload, ['request_id', 'questions', 'preview'])
            || !UUID.test(message.payload.request_id ?? '')) throw new AdapterError('invalid_protocol_order')
        feedbackId = message.payload.request_id
        try {
          const response = await waitForHost(() => ask(feedbackForm(message.payload.questions), childSignal), childSignal)
          childSignal.throwIfAborted()
          const answers = feedbackAnswers(response)
          send(child, { protocol_version: 1, run_id: runId, event: 'feedback',
            payload: { request_id: feedbackId, answers } })
          answered = true
        } catch {
          // Dismissal or lost UI is never an explicit skip.
          child.stdin.end()
        }
      } else if (message.event === 'verify_required') {
        if (!answered || verified || !exact(message.payload, ['request_id'])
            || !UUID.test(message.payload.request_id ?? '')) throw new AdapterError('invalid_protocol_order')
        const source = await waitForHost(() => verify(childSignal), childSignal)
        childSignal.throwIfAborted()
        send(child, { protocol_version: 1, run_id: runId, event: 'verify',
          payload: { request_id: message.payload.request_id, source } })
        verified = true
      } else if (['completed', 'failed', 'deferred'].includes(message.event)) {
        if (message.event === 'completed' && (!answered || !verified || message.payload.status !== 'complete')) {
          throw new AdapterError('invalid_protocol_order')
        }
        terminal = message
        child.stdin.end()
      } else throw new AdapterError('invalid_protocol_event')
    }
    const exit = await closed
    if (spawnFailed || !terminal || exit !== (terminal.event === 'completed' ? 0 : 1)) {
      throw new AdapterError('runner_failed')
    }
    // A committed completion remains authoritative even if cancellation races delivery.
    if (terminal.event !== 'completed') signal.throwIfAborted()
    return terminal.payload
  } finally {
    signal.removeEventListener('abort', cancel)
    feedbackLife.abort()
    if (cancelTimer) clearTimeout(cancelTimer)
    stopChild(child, true)
    await closed
  }
}

function present(result: JsonObject): NativeResult {
  if (result.status !== 'complete') {
    const code = typeof result.error_code === 'string' && /^[a-z][a-z0-9_]{0,80}$/.test(result.error_code)
      ? result.error_code : 'session_processing_failed'
    return { kind: 'error', text: `FBN analysis ${result.status === 'deferred' ? 'deferred' : 'failed'} (${code}).` }
  }
  const submission = result.submission
  if (!submission || typeof submission !== 'object') throw new AdapterError('invalid_result')
  const usage = submission.work_usage ?? {}
  const tokens = usage.total_tokens === null || usage.total_tokens === undefined ? 'unknown'
    : `${usage.total_tokens}${usage.partial ? ' (partial)' : ''}`
  return { kind: 'success', text: [
    'FBN analysis complete for the work before this command.',
    `Work turns: ${submission.timing?.work_turns ?? 'unknown'}. Work tokens: ${tokens}.`,
    `Assessed outcome: ${submission.analytics?.outcomes?.task_success?.label ?? 'unknown'}.`,
    result.saved_submission ? `Saved restricted report: ${result.saved_submission}` : 'Preview only; nothing was saved.',
    ...[uploadLine(result.upload)].filter((line): line is string => typeof line === 'string'),
  ].join('\n') }
}

export function createHandler(ctx: HostContext, checkout: string, lifecycle: AbortSignal, bridge: Bridge = runBridge, config: Configuration = {}, decide: Decide = runDecide): (invocation: NativeInvocation) => Promise<NativeResult> {
  const active = new Set<string>()
  return async invocation => {
    const session = invocation.agent?.session?.id
    if (typeof session !== 'string' || !session) return { kind: 'error', text: 'FBN analysis deferred (dsh_session_context_required).' }
    if (active.has(session)) return { kind: 'error', text: 'FBN analysis is already running in this conversation.' }
    active.add(session)
    const signal = AbortSignal.any([invocation.signal, lifecycle, AbortSignal.timeout(RUN_TIMEOUT)])
    try {
      const options = parseOptions(invocation.rawInput)
      const source = await captureSource(ctx, invocation, signal)
      const result = await bridge(checkout, { source, options },
        (questions, questionSignal) => ctx.userQuestions.ask({ questions, agent: invocation.agent, signal: questionSignal }),
        async verifySignal => {
          const current = await captureSource(ctx, invocation, verifySignal)
          if (current.session_id !== source.session_id || current.completed_before !== source.completed_before) {
            throw new AdapterError('dsh_native_binding_changed')
          }
          return current
        }, signal, config)
      if (result.status === 'complete' && result.upload) {
        result.upload = await resolveUpload(result.upload, checkout,
          (questions, questionSignal) => ctx.userQuestions.ask({ questions, agent: invocation.agent, signal: questionSignal }),
          decide, signal, config)
      }
      return present(result)
    } catch (error) {
      return { kind: 'error', text: signal.aborted ? 'FBN analysis deferred (cancelled).'
        : `FBN analysis failed (${error instanceof AdapterError ? error.code : 'session_processing_failed'}).` }
    } finally {
      active.delete(session)
    }
  }
}

export function apply(ctx: HostContext, config: Configuration = {}): void {
  const checkout = config.checkout ?? CHECKOUT
  if (typeof checkout !== 'string' || !isAbsolute(checkout)) throw new Error('FBN checkout must be an absolute path.')
  const lifetime = new AbortController()
  const handler = createHandler(ctx, checkout, lifetime.signal, runBridge, config)
  const pending = new Set<Promise<NativeResult>>()
  const tracked = (invocation: NativeInvocation) => {
    const task = handler(invocation)
    pending.add(task)
    void task.then(() => pending.delete(task), () => pending.delete(task))
    return task
  }
  ctx.effect(() => {
    const unregister = ctx.commands.register({
      name: COMMAND, description: 'Analyse this conversation with FBN', recordInput: false,
      input: { hint: 'Optional: no-save or an absolute output directory' }, handler: tracked,
    })
    return async () => { unregister(); lifetime.abort(); await Promise.allSettled([...pending]) }
  }, 'FBN native session analysis')
}
