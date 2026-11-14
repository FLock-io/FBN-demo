import { spawn } from 'node:child_process'
import { basename, dirname, isAbsolute, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'fbn-session-analysis'
export const inject = ['commands', 'sessionQuery', 'userQuestions']

const CHECKOUT = fileURLToPath(new URL('../../../', import.meta.url))
const COMMAND = 'fbn-summary'
const MAX_REQUEST = 16 * 1024 * 1024
const MAX_RESPONSE = 1024 * 1024
const MAX_EVENTS = 100_000
const RUN_TIMEOUT = 20 * 60 * 1000
const FEEDBACK_CHOICES = {
  will_use: new Map([['Yes', true], ['No', false]]),
  happy_with_work: new Map([['Positive', 'positive'], ['Neutral', 'neutral'], ['Negative', 'negative']]),
  worked_score: new Map([1, 2, 3, 4, 5].map(score => [String(score), score])),
}

class SummaryError extends Error {}

function options(raw) {
  const argument = raw.trim()
  if (!argument) return {}
  if (argument === '--preview') return { no_save: true }
  const destination = /^--output-directory[ \t]+([^\r\n\x00]+)$/.exec(argument)?.[1]
  if (destination && isAbsolute(destination)) return { output_directory: destination }
  throw new SummaryError('Usage: /fbn-summary [--preview | --output-directory /absolute/directory]')
}

async function capture(ctx, invocation, signal) {
  const id = invocation.agent?.session?.id
  if (typeof id !== 'string' || !id || typeof invocation.commandId !== 'string') {
    throw new SummaryError('FBN summary deferred. This conversation could not be verified.')
  }
  const observation = await ctx.sessionQuery.observeSession(id, { signal, projectionMode: 'none' })
  try {
    if (observation.source !== 'live' || observation.header.id !== id || observation.header.origin === 'subagent') {
      throw new SummaryError('FBN summary deferred. This conversation could not be verified.')
    }
    if (observation.cursor >= MAX_EVENTS) {
      throw new SummaryError('FBN summary deferred. The session exceeds the Desktop event limit.')
    }
    const events = observation.events
    const cutoff = events.findLast(event => event.type === 'command/run'
      && event.data.commandId === invocation.commandId && event.data.name === COMMAND)?.seq
    if (!Number.isSafeInteger(cutoff) || cutoff < 0 || cutoff >= events.length) {
      throw new SummaryError('FBN summary deferred. The command boundary could not be verified.')
    }
    return { snapshot: { session_id: id, events: events.slice(0, cutoff) }, session_id: id, completed_before: cutoff }
  } finally {
    observation[Symbol.dispose]()
  }
}

function feedbackForm(questions) {
  if (!Array.isArray(questions) || questions.length !== Object.keys(FEEDBACK_CHOICES).length
      || new Set(questions.map(item => item?.field)).size !== questions.length) {
    throw new Error('Invalid feedback questions')
  }
  return questions.map(({ field, question, scale }) => {
    if (!Object.hasOwn(FEEDBACK_CHOICES, field) || typeof question !== 'string') {
      throw new Error('Invalid feedback question')
    }
    return {
      id: field, question, ...(typeof scale === 'string' ? { detail: scale } : {}),
      options: [...FEEDBACK_CHOICES[field].keys()].map(label => ({ label })),
    }
  })
}

function feedbackAnswer(response) {
  if (!Array.isArray(response?.answers) || response.answers.length !== Object.keys(FEEDBACK_CHOICES).length) {
    throw new Error('Invalid feedback answer')
  }
  const answer = {}
  for (const { id, selected, custom } of response.answers) {
    if (!Object.hasOwn(FEEDBACK_CHOICES, id) || Object.hasOwn(answer, id)
        || !Array.isArray(selected) || selected.length > 1 || (custom !== undefined && custom !== '')) {
      throw new Error('Invalid feedback choice')
    }
    const choices = FEEDBACK_CHOICES[id]
    if (selected.length && !choices.has(selected[0])) throw new Error('Invalid feedback choice')
    answer[id] = selected.length ? choices.get(selected[0]) : null
  }
  return Object.values(answer).every(value => value === null) ? null : answer
}

async function* receive(child) {
  let buffer = Buffer.alloc(0)
  let received = 0
  for await (const chunk of child.stdout) {
    received += chunk.length
    if (received > MAX_RESPONSE) throw new Error('FBN response exceeds the size limit')
    buffer = Buffer.concat([buffer, chunk])
    let newline
    while ((newline = buffer.indexOf(10)) !== -1) {
      const line = buffer.subarray(0, newline)
      buffer = buffer.subarray(newline + 1)
      yield JSON.parse(line.toString('utf8'))
    }
  }
  if (buffer.length) throw new Error('Incomplete FBN response')
}

export async function runBridge(checkout, request, ask, signal) {
  const line = JSON.stringify(request) + '\n'
  if (Buffer.byteLength(line) > MAX_REQUEST) {
    throw new SummaryError('FBN summary deferred. The session exceeds the Desktop size limit.')
  }
  signal.throwIfAborted()
  const child = spawn('python3', ['-B', '-m', 'fbn.session_analysis.dsh_desktop'], {
    cwd: checkout, stdio: ['pipe', 'pipe', 'ignore'],
  })
  const close = new Promise(resolve => child.once('close', resolve))
  const feedbackLife = new AbortController()
  const feedbackSignal = AbortSignal.any([signal, feedbackLife.signal])
  // A spawn failure or closed stdin surfaces through the missing result or
  // nonzero exit. Never relay subprocess diagnostics to the conversation.
  child.on('error', () => {})
  child.stdin.on('error', () => {})
  const cancel = () => child.kill('SIGKILL')
  signal.addEventListener('abort', cancel, { once: true })
  child.once('close', () => feedbackLife.abort())
  let prompted = false
  let answered = false
  let result
  try {
    child.stdin.write(line, 'utf8')
    for await (const message of receive(child)) {
      if (result) throw new Error('Unexpected FBN response')
      if (message?.event === 'feedback' && !prompted) {
        prompted = true
        const form = feedbackForm(message.questions)
        try {
          const response = await ask(form, feedbackSignal)
          feedbackSignal.throwIfAborted()
          const answer = feedbackAnswer(response)
          child.stdin.end(JSON.stringify(answer) + '\n')
          answered = true
        } catch {
          // EOF is dismissal or an unavailable question UI. An explicit skip
          // sends JSON null so the workflow can still publish the report.
          child.stdin.end()
        }
      } else if (message?.event === 'result' && ['complete', 'deferred', 'failed'].includes(message.status)
                 && (message.status !== 'complete' || answered)) {
        result = message
        child.stdin.end()
      } else {
        throw new Error('Invalid FBN response')
      }
    }
    const code = await close
    signal.throwIfAborted()
    if (!result || code !== (result.status === 'complete' ? 0 : 1)) throw new Error('FBN did not return a result')
    return result
  } finally {
    signal.removeEventListener('abort', cancel)
    if (child.exitCode === null && child.signalCode === null) cancel()
    await close
  }
}

function present(result, customDirectory) {
  if (result.status !== 'complete') {
    const code = typeof result.error_code === 'string' && /^[a-z][a-z0-9_]{0,80}$/.test(result.error_code)
      ? result.error_code : 'session_processing_failed'
    return { kind: 'error', text: `FBN summary ${result.status} (${code}).` }
  }
  const { submission, saved_submission: saved } = result
  const { work_usage: usage, timing, analytics, provenance, human_feedback: feedback } = submission
  const { classification, outcomes } = analytics
  const tokenTotal = usage.total_tokens === null ? 'unavailable'
    : `${usage.total_tokens}${usage.partial ? ' (partial)' : ''}`
  const workModel = [...new Set(submission.work_setup.map(setup => setup.model))].join(', ') || 'unknown'
  const location = saved
    ? customDirectory
      ? `Saved ${basename(saved)} in the requested directory.`
      : `Saved restricted report to ${join('data', 'local', basename(dirname(saved)), basename(saved))} in the FBN checkout.`
    : 'Preview only.'
  return {
    kind: 'success',
    text: [
      'FBN summary complete for turns closed before this command.',
      `Work turns: ${timing.work_turns ?? 'unknown'}. Work tokens: ${tokenTotal}. Work model: ${workModel}.`,
      `Category: ${classification.primary_category}. Difficulty: ${classification.difficulty}. Assessed outcome: ${outcomes.task_success.label}.`,
      `Evaluator: ${provenance.evaluator.model}.`,
      feedback ? 'User feedback recorded.' : 'User feedback skipped.',
      location,
    ].join('\n'),
  }
}

export function createHandler(ctx, checkout, lifecycle, bridge = runBridge) {
  const active = new Set()
  return async invocation => {
    const signal = AbortSignal.any([invocation.signal, lifecycle, AbortSignal.timeout(RUN_TIMEOUT)])
    const sessionId = invocation.agent?.session?.id
    if (active.has(sessionId)) return { kind: 'error', text: 'This conversation already has a running FBN summary.' }
    active.add(sessionId)
    try {
      const output = options(invocation.rawInput)
      signal.throwIfAborted()
      const request = await capture(ctx, invocation, signal)
      const result = await bridge(checkout, { ...request, ...output }, (questions, questionSignal) =>
        ctx.userQuestions.ask({ questions, agent: invocation.agent, signal: questionSignal }), signal)
      return present(result, output.output_directory !== undefined)
    } catch (error) {
      return { kind: 'error', text: error instanceof SummaryError ? error.message : signal.aborted
        ? 'FBN summary cancelled or timed out.'
        : 'FBN summary failed (session_processing_failed).' }
    } finally {
      active.delete(sessionId)
    }
  }
}

export function apply(ctx, config = {}) {
  const checkout = config.checkout ?? CHECKOUT
  if (typeof checkout !== 'string' || !isAbsolute(checkout)) {
    throw new Error('FBN checkout must be an absolute path.')
  }
  const lifecycle = new AbortController()
  const handler = createHandler(ctx, checkout, lifecycle.signal)
  ctx.effect(() => {
    const unregister = ctx.commands.register({
      name: COMMAND,
      description: 'Summarize this conversation with FBN',
      input: { hint: 'Optional: --preview or --output-directory /absolute/directory' },
      recordInput: false,
      handler,
    })
    return () => {
      unregister()
      lifecycle.abort()
    }
  }, 'FBN summary command')
}
