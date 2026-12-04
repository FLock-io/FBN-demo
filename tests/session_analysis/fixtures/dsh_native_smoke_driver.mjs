// Test-only driver: real installed DSH services, fictional seeded sessions and
// declared controlled answers. It is never part of the distributed plugin.
import { randomUUID } from 'node:crypto'
import { readFileSync, readdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

export const name = 'fbn-native-smoke-driver'
export const inject = ['agents', 'commands', 'sessionQuery', 'userQuestions']

export function checkOutcome(kind, questions, execution, rejected) {
  const succeeded = execution?.result?.kind === 'success'
  const fail = code => {
    const error = new Error(`Case ${kind} failed (${code}).`)
    error.publicCode = code
    throw error
  }
  // Preserve the adapter's public failure before checking whether analysis
  // reached feedback. No raw result text or startup diagnostics are relayed.
  if (['answered', 'skip', 'save'].includes(kind) && !succeeded) {
    const code = /\(([a-z][a-z0-9_]{0,80})\)/.exec(execution?.result?.text ?? '')?.[1]
    fail(code ?? (rejected ? 'native_command_rejected' : 'native_command_failed'))
  }
  if (questions !== 1) fail('native_feedback_group_count')
  if (['dismiss', 'cancel'].includes(kind) && succeeded) fail('native_unexpected_publication')
  return succeeded
}

export function apply(ctx, config) {
  let started = false
  const handles = []
  const cases = new Map()
  const records = []
  let UserQuestionError
  let shutdownComplete = false
  ctx.on('user-questions/request', async (request, next) => {
    const entry = cases.get(request.agent)
    if (!entry) return next()
    entry.questions += 1
    if (request.questions.map(q => q.id).join(',') !== 'will_use,happy_with_work,worked_score') {
      throw new Error('Native questions were not grouped correctly')
    }
    if (request.questions[2].options.map(q => q.label).join(',') !== '1,2,3,4,5,Skip') {
      throw new Error('Native rating order changed')
    }
    if (entry.kind === 'dismiss') throw new UserQuestionError('Declared fictional dismissal', 'ASK_CANCELLED')
    if (entry.kind === 'cancel') {
      entry.abort.abort()
      throw new UserQuestionError('Declared fictional cancellation', 'ASK_ABORTED')
    }
    if (entry.kind === 'shutdown') {
      entry.pending()
      return new Promise((_resolve, reject) => {
        const abort = () => {
          entry.questionAborted = true
          reject(new UserQuestionError('Declared fictional host shutdown', 'ASK_ABORTED'))
        }
        if (request.signal.aborted) abort()
        else request.signal.addEventListener('abort', abort, { once: true })
      })
    }
    if (entry.barrier) {
      entry.barrier.owners.add(request.agent)
      if (entry.barrier.owners.size === 2) entry.barrier.release()
      await entry.barrier.promise
    }
    return { answers: request.questions.map(question => ({ id: question.id,
      selected: [entry.kind === 'skip' ? 'Skip' : { will_use: 'Yes', happy_with_work: 'Neutral', worked_score: String(entry.score ?? 4) }[question.id]] })) }
  })

  async function run() {
    if (started) return
    started = true
    const require = createRequire(config.runtimeAnchor)
    ;({ UserQuestionError } = await import(pathToFileURL(require.resolve('@deepseek-ai/dsh-user-questions')).href))
    const seed = JSON.parse(readFileSync(config.fixture, 'utf8'))
    for (let i = 0; i < 2; i += 1) {
      const ownSeed = structuredClone(seed)
      for (const event of ownSeed) {
        if (event.type === 'request/header') event.data.header.config.model = `fictional-native-model-${i + 1}`
        if (event.type === 'assistant/message') event.data.message.source.model = `fictional-native-model-${i + 1}`
      }
      handles.push(await ctx.agents.create({
        sessionId: `fictional-native-dsh-${randomUUID()}`,
        meta: { cwd: config.workspace }, seed: ownSeed,
        agentOptions: { provider: 'fictional', model: 'fictional-model' },
      }))
    }
    for (const [index, kind] of config.cases.entries()) {
      if (kind === 'concurrent') {
        let release
        const barrier = { promise: new Promise(resolve => { release = resolve }), owners: new Set(), release: () => release() }
        const entries = handles.map((handle, i) => ({ agent: handle.agent, kind: 'answered', questions: 0,
          abort: new AbortController(), score: i === 0 ? 4 : 2, barrier }))
        for (const entry of entries) cases.set(entry.agent, entry)
        const executions = await Promise.all(entries.map(entry => ctx.commands.execute(entry.agent,
          `/fbn-session-analysis ${config.outputDirectory}`, [], entry.abort.signal)))
        for (const [i, execution] of executions.entries()) {
          const entry = entries[i]
          cases.delete(entry.agent)
          if (entry.questions !== 1 || execution?.result?.kind !== 'success') {
            throw new Error('Concurrent sessions did not both complete with separate grouped questions')
          }
          const line = execution.result.text.split('\n').find(text => text.startsWith('Saved restricted report: '))
          const filename = line?.slice('Saved restricted report: '.length)
          if (typeof filename !== 'string' || !filename.startsWith(config.outputDirectory + '/')) {
            throw new Error('Saved report location was not returned in the selected directory')
          }
          const record = JSON.parse(readFileSync(filename, 'utf8'))
          if (record.human_feedback.worked_score !== entry.score
              || record.work_setup.some(setup => setup.model !== `fictional-native-model-${i + 1}`)) {
            throw new Error('Source or answer crossed concurrent sessions')
          }
          records.push({ case: kind, grouped_questions: entry.questions, command_success: true, source_and_answers_bound: true })
        }
        continue
      }
      const owner = handles[index % handles.length].agent
      const abort = new AbortController()
      const entry = { kind, questions: 0, abort }
      cases.set(owner, entry)
      if (kind === 'shutdown') {
        let pending
        const reached = new Promise(resolve => { pending = resolve })
        entry.pending = pending
        const before = readdirSync(config.outputDirectory).length
        const execution = ctx.commands.execute(owner, '/fbn-session-analysis no-save', [], abort.signal)
          .then(value => ({ value }), () => ({ rejected: true }))
        await reached
        // The actual host root lifecycle disposes the maintained FBN plugin.
        // Its cleanup must abort the owned question/runner and await teardown.
        await ctx.root.fiber.dispose()
        shutdownComplete = true
        const settled = await execution
        cases.delete(owner)
        const trace = readFileSync(config.fixtureTrace, 'utf8').trim().split('\n').filter(Boolean).map(line => JSON.parse(line))
        const pids = trace.filter(row => row.event === 'started').map(row => row.pid)
        const childrenStopped = pids.every(pid => {
          try { process.kill(pid, 0); return false } catch (error) { return error.code === 'ESRCH' }
        })
        if (!entry.questionAborted || !childrenStopped || readdirSync(config.outputDirectory).length !== before
            || settled.value?.result?.kind === 'success') {
          throw new Error('Actual host shutdown did not release the question/owned runner without publishing')
        }
        records.push({ case: kind, grouped_questions: entry.questions, root_disposed: true,
          question_aborted: entry.questionAborted, owned_children_stopped: childrenStopped,
          no_publication: true })
        continue
      }
      const callsBefore = kind === 'permission' ? readFileSync(config.fixtureTrace, 'utf8').split('\n')
        .filter(line => line && JSON.parse(line).event === 'model_call').length : undefined
      let execution, rejected = false
      try {
        execution = await ctx.commands.execute(owner,
          `/fbn-session-analysis ${kind === 'save' ? config.outputDirectory : kind === 'permission' ? config.deniedOutputDirectory : 'no-save'}`, [], abort.signal)
      } catch {
        rejected = true
      }
      cases.delete(owner)
      if (kind === 'permission') {
        const callsAfter = readFileSync(config.fixtureTrace, 'utf8').split('\n')
          .filter(line => line && JSON.parse(line).event === 'model_call').length
        if (entry.questions !== 0 || callsAfter !== callsBefore || execution?.result?.kind !== 'error'
            || !execution.result.text.includes('(output_permission_denied)')
            || readdirSync(config.deniedOutputDirectory).length) {
          throw new Error('Actual read-only output denial did not stop before questions/evaluation')
        }
        records.push({ case: kind, grouped_questions: 0, evaluator_calls: 0,
          permission_error: 'output_permission_denied', no_publication: true })
        continue
      }
      const succeeded = checkOutcome(kind, entry.questions, execution, rejected)
      const observation = await ctx.sessionQuery.observeSession(owner.session.id, { projectionMode: 'none' })
      try {
        const commands = observation.events.filter(event => event.type === 'command/run' && event.data.name === 'fbn-session-analysis')
        if (!commands.length) throw new Error('Actual native command event was not recorded')
      } finally { observation[Symbol.dispose]() }
      records.push({ case: kind, grouped_questions: entry.questions, command_success: succeeded, rejected })
    }
    const reports = readdirSync(config.outputDirectory).filter(name => name.endsWith('.json')).map(name =>
      JSON.parse(readFileSync(join(config.outputDirectory, name), 'utf8')))
    const expectedReports = config.cases.reduce((count, kind) => count + (kind === 'save' ? 1 : kind === 'concurrent' ? 2 : 0), 0)
    if (reports.length !== expectedReports) throw new Error('Unexpected saved report count')
    for (const record of reports) {
      if (record.schema !== 'fbn-session-submission-1' || record.timing.work_turns !== 3
          || ![2, 4].includes(record.human_feedback?.worked_score)) throw new Error('Saved native report failed verification')
      const serialized = JSON.stringify(record)
      if (serialized.includes('fictional-native-dsh-') || serialized.includes(config.privateMarker)) {
        throw new Error('Private fictional source marker leaked into restricted report')
      }
    }
    return { cases: records, report_count: reports.length, report_turns: reports.map(record => record.timing.work_turns),
      evaluator_models: reports.map(record => record.provenance.evaluator.model) }
  }

  ctx.effect(() => {
    const start = setImmediate(() => { void run().then(
      result => {
        process.stdout.write(JSON.stringify({ native_smoke: 'passed', ...result }) + '\n')
        setImmediate(() => {
          if (shutdownComplete) process.exit(0)
          else void ctx.root.fiber.dispose().then(() => process.exit(0))
        })
      },
      error => {
        // Only declared public adapter/assertion codes are emitted. Startup
        // diagnostics and source-bearing error messages stay out of status.
        const publicCode = typeof error.publicCode === 'string' ? error.publicCode : 'dsh_native_smoke_failed'
        process.stdout.write(JSON.stringify({ native_smoke: 'failed', error_code: publicCode,
          error: error.publicCode ? error.message : 'Controlled native runtime check failed.' }) + '\n')
        setImmediate(() => {
          if (shutdownComplete) process.exit(1)
          else void ctx.root.fiber.dispose().then(() => process.exit(1))
        })
      },
    ) })
    return () => clearImmediate(start)
  }, 'FBN isolated native smoke')
}
