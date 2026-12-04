# Common harness implementation plan: Codex, OpenCode and DSH

## Glossary

- FBN: FLock Benchmark Network, this project.
- Harness: the application and runtime hosting the conversation being analysed. DSH means DeepSeek Harness Desktop. Pi is the harness whose native FBN command provides the architectural reference.
- Skill: instructions and supporting resources that an assistant loads to perform a workflow. Native command: executable code invoked by the host application without asking the conversation model to orchestrate the work.
- Host adapter: a small bridge that obtains the receiving conversation, freezes its work boundary, presents questions and manages execution inside one harness.
- Source reader: code that translates a harness's saved records or native snapshot into FBN's common captured representation.
- Session / turn: one conversation / one recorded cycle of agent work within it. Invocation: one request to run FBN. Terminal work: work with a recorded end status eligible under its source reader's rules, rather than an active unfinished turn.
- Cutoff or work boundary: the point before FBN's own invocation and control activity; later events are outside the assessed work.
- Runtime binding: host-provided evidence connecting an invocation to its actual receiving session and work boundary. It is distinct from a path or identifier supplied by the model.
- Parent conversation / subagent: the receiving main conversation / an agent execution delegated from it, which can have separate context and records. Ephemeral evaluation: a worker execution requested without durable conversation history; it does not guarantee absence of host-managed runtime files.
- Frozen input: the selected work held in memory for a run. Fingerprint: a content digest used to detect changes. Eligible-work fingerprint: a digest of the selected work, excluding later control activity and physical-file bookkeeping.
- Evaluator: the separately configured model execution producing narrative/evidence and assessment. OpenCode Go is the model service currently used for OpenCode and DSH evaluation. Work model: the model recorded as performing the original work.
- Controller: the small owner of one active invocation's lifecycle and feedback exchange; it delegates analysis to the existing workflow. Callback: a function that the workflow invokes at a defined point, such as when feedback is needed. Transport: the mechanism carrying evaluator requests or adapter messages.
- Protocol: versioned, structured messages exchanged between a controller and a host adapter. Run identifier: an opaque value identifying that invocation, not the source session.
- CLI: command-line interface. MCP: Model Context Protocol, the tool interface used by the current OpenCode integration. API: application programming interface exposed by a host or service.
- JSON / JSONL: structured text records / one such record per line. Standard input/output: the process streams used to exchange messages without intermediate payload files.
- Restricted submission: the existing report containing only explicitly permitted fields, labels, numbers, dates and optional human feedback. Private archive: the separately requested detailed record containing private source and analysis material.
- Explicit skip: a person's deliberate choice to leave feedback unanswered. Dismissal: closing a question or losing its connection without that choice. Deferred: unfinished work that must not be reported as successfully published.
- Idempotent finalisation: repeating the same finalisation request returns the same result without creating another report or revision.
- Fixture / smoke test: fictional controlled test input / a small end-to-end check in a real target harness.
- P0–P6: the implementation phases defined below. A phase gate is evidence required before dependent work proceeds, not an additional user-approval stage.
- Goal mode: execution against a persistent chat objective with explicit completion conditions. Checkpoint: a concise record of completed work, current evidence and the next useful action, used to continue across turns.
- Permission boundary: a filesystem, network, application or account restriction enforced by the execution environment. Worktree: a separate checkout of a Git branch sharing the repository's history.
- Isolated host profile: temporary application settings used for fictional testing without changing the user's usual configuration. Controlled test answers: declared fictional feedback used to test the interaction, never presented as the user's ratings of real work.
- SDK: software development kit, providing a host's programmatic interfaces. App-server: the Codex client interface used for isolated runtime verification.
- SHA256: Secure Hash Algorithm with 256-bit output, used for exact source fingerprints.

## Status, objective and scope

Date: 2026-12-02. Baseline: `main` at `8dccb3a`. Implementation branch: `harness-common-implementation-codex-opencode-dsh`.

This plan was executed under the explicitly authorised goal-mode request on 2026-12-02. Implementation and required controlled native-runtime verification are complete; the execution checkpoint links the evidence. The autonomous execution contract below governed the work, including reversible FBN-specific registration for controlled tests. Dedicated test instances were used; installation into the user's normal profiles remains separate. No commit, push, merge, deployment, credential or security-setting change was performed by the agent.

Converge Codex, OpenCode and DSH on Pi's separation of responsibilities: executable host adapters own session context and user interaction; the existing Python workflow owns capture validation, evaluator calls, report construction and publication. Reduce orchestration performed by the model whose work is being assessed.

Deliver one common invocation contract, three host integrations and maintained compatibility paths. Keep the solution small: reuse `run_session_analysis`, existing readers, validators, evaluator transports and output policy. Introduce no replacement analysis engine, required application server, global current-session file or general-purpose integration framework.

Pi is a read-only architectural reference and regression target. Leave `.pi/**`, `fbn/session_analysis/capture/pi.py` and existing Pi-specific tests unchanged. Pi-only branches and sections inside shared files must also remain unchanged; adapt generic infrastructure around them. Preserve Pi's command, reader behaviour, feedback menus, evaluator settings, default CLI exchange and launcher protocol. Shared Python internals may change for the three target harnesses only when Pi behaviour remains compatible; place new compatibility coverage in common tests rather than editing Pi-specific code. Claude is a regression target; changing its visible-conversation evaluation method or native interfaces is outside this implementation. Changing evaluator models, scoring definitions, historical data, dashboard metrics, network ingestion or deployment is also outside scope. The feedback-presentation alignment below is an explicit interaction change within scope.

This plan supplements the earlier [unified session skill proposal](2026-11-05-unified-session-skill.md). Current source and active guides govern existing behaviour; historical proposal defaults do not override them.

## Goal-mode execution contract

### Objective and start instruction

When the user requests implementation in goal mode, use the objective below with this file as the detailed specification. This is a proposed starter objective, not an instruction to activate a goal while editing the plan. The [official Goals guide](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex) describes persistent objectives and evidence-based completion; [developer commands](https://learn.chatgpt.com/docs/developer-commands) support pointing a short objective at a longer specification file.

```text
Implement docs/proposals/2026-12-02-common-harness-implementation-plan.md on harness-common-implementation-codex-opencode-dsh. Continue through implementation, debugging, tests, packaging and the required controlled live checks for Codex, OpenCode and DSH. Follow the plan's autonomous execution scope without phase-by-phase confirmation. Keep Pi-specific files and behaviour unchanged, preserve evaluator profiles and report/data compatibility, and use fictional sessions for testing. Leave reviewable local changes and concise verification evidence. Continue independent work when a host is unavailable; request only a genuinely necessary access or manual step after preparing its concrete artifact. Mark complete only when all three hosts meet the plan's completion criteria. Do not commit, push, deploy or change personal host profiles unless separately authorised in the session.
```

Do not invent a token, time or spending budget. Honour limits actually supplied by the user or execution environment. Starting this objective does not widen filesystem, network or application permissions.

### Work that proceeds without repeated confirmation

Once execution is requested, treat the following as routine work within that request. Perform it without asking whether to start each phase, select each file, run each check, fix an ordinary failure or continue to the next phase:

- Inspect relevant source, installed public host interfaces and official documentation; investigate the capability questions in P0.
- Make the scoped repository changes, add meaningful tests, repair regressions caused by the change, update documentation and build ignored release artifacts in repository or temporary directories.
- Use existing installed tools and project-local dependencies. If another dependency is essential, keep its installation reproducible and scoped to the checkout or a disposable test directory; avoid system-wide changes.
- Delegate independent tasks with explicit file ownership, integrate their results and resolve conflicts while preserving unrelated edits. Keep the designated branch; create an isolated worktree under `FBN-demo-worktrees` only if useful.
- Run focused tests, the required repository gate, extracted-bundle checks and controlled host tests. Reuse existing authenticated evaluator integrations for the bounded validation required by this plan, subject to actual tool/network permissions. Do not create new accounts, purchase access or change billing plans.
- Choose reversible implementation details from the plan and current source. Names and file layout are proposals; choose the smallest design satisfying the contracts without asking the user to decide routine engineering details.
- Retry a failed check after a relevant fix, and continue with independent phases when another phase lacks host access. Do not repeat successful expensive model tests without a change or unresolved concern that justifies them.

Phase gates are technical checks evaluated by the implementing agent. They do not require a meeting, user sign-off, extra review agent or a fresh authorisation. The fixed scope, Pi protection, evaluator choices and compatibility requirements are defaults to implement, not questions to reopen.

### Permissions and exceptional user action

Use the available sandbox and tool approval mechanisms for actions already within the implementation request; do not add a conversational confirmation before an action merely because the environment also reviews it. Honour authorisation already provided in the session and do not ask for it again.

Prefer temporary projects, isolated host profiles and reversible local registration for tests when the host supports them. Read existing credentials only through the integrations that already use them; never print, copy into artifacts, replace or probe unrelated credentials. A permission-check failure is evidence to handle, not a reason to fabricate a passing test.

Persistent changes to personal host profiles, new credential setup, sign-in performed by the user, disruptive application restarts, edits outside the authorised workspace, commits, pushes and deployment are not additional implied deliverables. Do not perform them merely to reduce prompts. First use an authorised temporary alternative or finish the code and prepare the exact local configuration diff, package or reversible command needed. If the same action is later explicitly authorised, carry it through without re-requesting approval.

Run an early access preflight once, record unavailable capabilities and continue every independent implementation and verification task. If a real permission or manual step remains necessary, present one concise request for the related outstanding work, containing:

1. The exact action or missing access and why it is necessary.
2. The prepared artifact/configuration diff or command, its scope and how to reverse it.
3. The specific verification it will unlock; work already completed must not be repeated.

Ask only for the irreducible step; avoid broad permission grants, hypothetical approval checklists and repeated reminders. If automatic approval review rejects an action, use a permitted alternative where possible; otherwise identify the denied action and actual reason in the remaining request. Do not weaken sandbox settings or bypass review to satisfy the minimum-interruption objective. [Permission documentation](https://learn.chatgpt.com/docs/permission-modes) explains that automatic review does not enlarge the sandbox boundary.

For native feedback tests, use controlled fictional answers through supported test interfaces where possible. These validate the question/answer mechanics; they must never enter real human-feedback records. If manual interaction is unavoidable, prepare one disposable session and a short test sequence covering the required answer/skip/dismiss cases together, instead of interviewing the user repeatedly during development.

### Continuation and completion

- Continue from the latest useful state across turns. Maintain phase checkboxes and a compact execution checkpoint in this plan: current revision/worktree, changed areas, checks already run, remaining evidence and the next action. Record no private session content, credentials or raw diagnostics.
- After interruption or context compaction, read that checkpoint and inspect current repository state; resume pending work rather than restarting discovery or asking the user to re-authorise the same scope.
- Use completion notifications or blocking waits for workers and long checks. Send concise progress when findings, failures, decisions or remaining work change; avoid repeated polling of unchanged state.
- An unanswered feedback test, unavailable host or missing access leaves the related gate incomplete. Continue independent work, then make the concrete remaining request above. Follow the actual goal lifecycle rules; do not claim completion, silently waive live checks or repeatedly attempt an unchanged denied action.
- At handoff, distinguish each host's implementation, fixture verification and live verification. The goal is complete only when the stated three-host completion criteria hold. Leave local changes for review unless the user also authorised a commit or publication.

## Baseline and intended changes

| Harness | Current implementation | Planned change |
|---|---|---|
| Codex | The [in-session skill handoff](../../fbn/session_analysis/skill/references/in-session.md) asks the assistant to select a session and cutoff, keep Python alive, collect feedback and send it through standard input. | Move trusted context selection and lifecycle handling into an executable integration. Keep the skill as a thin invocation/presentation layer where the host requires one. |
| OpenCode | [The local tool](../../fbn/session_analysis/opencode_mcp.py) receives `ai.opencode/sessionID`, exports that session and uses [native forms](../../fbn/session_analysis/opencode_forms.py). | Preserve working runtime binding and forms; delegate common lifecycle and feedback semantics to the shared controller. Native slash-command registration is optional, subject to the target Desktop interface. |
| DSH | [The skill](../../.dsh/skills/fbn-session-analysis-dsh/SKILL.md) coordinates `inspect`, questions and `run`; [the helper](../../fbn/session_analysis/dsh_skill.py) validates a frozen prefix and output permissions. | Add a native command adapter owning capture, questions, cancellation and the runner. Retain the current skill path during migration. |
| Pi reference | [The extension](../../.pi/extensions/fbn-session-analysis.ts) obtains its own session file, starts the common runner and answers its feedback request through native menus. | Preserve its existing launcher exchange. Adopt its ownership boundaries, with a stricter new protocol for the three target adapters. |

The [shared workflow](../../fbn/session_analysis/workflow.py) already performs both semantic stages. The main work is at its invocation boundary, not in its prompts or scoring. Current [SessionInput](../../fbn/session_analysis/input.py) carries source-specific fields; live OpenCode also uses a batch-mode exception to collect feedback. Replace that exception with an explicit current-session representation as callers migrate.

DSH's installed `0.2.2-rc.2` application was inspected during the preceding review. Its bundled first-party documentation and implementation expose `commands.register`, `sessionQuery.observeSession` and `userQuestions.ask`, including receiving-agent context and cancellation. This establishes interface availability, not a successful native FBN invocation. Commit `ee0dc7e` removed an earlier native adapter; inspect its parent for design reference, without restoring it unchanged. The reason for that replacement is undocumented.

For Codex, [official hook documentation](https://learn.chatgpt.com/docs/hooks) describes host-provided session identity, transcript path and turn context. It does not by itself establish a reliable connection between a hook and a separate FBN tool invocation. P0 must prove that connection in the target client. Transcript format compatibility also needs explicit checks.

## Decisions and preserved behaviour

1. **One analysis implementation.** Continue calling `run_session_analysis`. Keep its evidence checks, bounded retries, original-dialogue assessment, source/settings validation and independent save choices. A controller must not recreate those stages.
2. **Evaluator policy stays fixed.** Codex uses `gpt-6-luna` with medium reasoning; OpenCode and DSH use OpenCode Go with `deepseek-v4.1-flash` and high reasoning. Both stages use the resolved profile. No parent-model inheritance or fallback. Preserve separate work-model and evaluator usage. [Configuration owner](../../fbn/session_analysis/config.py).
3. **Current-session context comes from the host.** A current-session tool accepts save controls, not a model-selected session identifier or transcript path. An explicitly selected saved file remains a valid batch/compatibility operation, with its different binding guarantee documented.
4. **A common boundary means common semantics, not one timestamp format.** Select eligible terminal work before the FBN invocation; exclude its control turn, feedback and evaluator activity. Preserve reader-specific interrupted/unfinished-work rules. Use host turn/command identifiers or sequence boundaries where available; timestamp fallback requires demonstrated exclusion of the invocation turn. Do not silently include work completed after the user invoked FBN.
5. **Feedback is one grouped question set, asked once.** Preserve reuse, satisfaction and worked-score fields, with score choices `1, 2, 3, 4, 5` in that order. Individual skips are `null`; explicit all-skip is accepted. Dismissal, missing input or elapsed time never becomes skip.
6. **Align feedback presentation for the three migrated adapters.** Retain the shared workflow's existing pre-publication feedback stage. Before answers, show neutral progress/coverage information, withholding automatic acceptance, satisfaction and success verdicts until feedback is answered or explicitly skipped. This reduces influence on human ratings without moving semantic stages. DSH will collect answers after analysis rather than its current pre-analysis interview; document and test that change. Pi's existing presentation stays compatible in this scope.
7. **Preserve saved formats and storage.** Keep `fbn-session-submission-1`, existing browser readers, record identities, revisions, reviews and `data/local/` paths. Restricted saving stays enabled by default with Shanghai-dated folders; detailed archives need their separate explicit option. Do not add orchestration fields to the strict submission schema.
8. **Keep detailed working data in memory.** No raw transcripts, narratives, evidence, identities, credentials or diagnostics in application intermediate files, status logs or chat previews. Use process streams or host-owned in-memory calls. Preserve Codex ephemeral/history-off evaluation settings without adding an operating-system write-denial wrapper. Host-managed runtime files and provider retention remain outside this application guarantee.

## Target structure and interfaces

```text
Native command or thin invocation skill
  -> host adapter: verified receiving session + work boundary + save choices
  -> source reader: frozen common input + coverage + verification rule
  -> invocation controller
       -> existing run_session_analysis
       -> grouped feedback request -> host-native questions -> typed answers
       -> existing validation and publication
  -> restricted result / public failure or deferral
```

Use a synchronous in-process callback where it already works, as in OpenCode, and a thin process-stream bridge where the host needs it, as in DSH. Both consume the same question, result and lifecycle contracts. A persistent tool process may retain active runs for its host lifetime; do not require an additional always-on service merely to unify transports.

Proposed implementation locations, to keep responsibility clear:

| Owner / location | Responsibility |
|---|---|
| `fbn/session_analysis/invocation.py` — new, if needed | Per-run ownership, duplicate-run guard, feedback binding, cancellation and terminal-result handling. |
| `fbn/session_analysis/runner_protocol.py` — new | Versioned event/answer validation and process-stream bridge. |
| `fbn/session_analysis/mcp_peer.py` — shared native tool transport | Bidirectional requests, grouped-form routing, concurrent call ownership, cancellation and bounded transport teardown. Host binding and source selection remain in their adapters. |
| `workflow.py`, `input.py`, `cli.py` | Minimal integration with existing analysis and capture; an explicit live-input path; compatibility for current callers. |
| `capture/` | Existing source readers plus narrowly scoped native-source bridges. |
| `opencode_mcp.py`, `opencode_forms.py` | OpenCode-specific context, export, form and host deadline handling. |
| `codex_adapter.py` — proposed | Codex host-context handoff and lifecycle integration; separate from evaluator code in `transports/memory_codex.py`. |
| `.dsh/plugins/fbn-session-analysis/` — proposed | Small native command and question bridge using current DSH interfaces, subject to P0's capability test. Python analysis remains canonical under `fbn/session_analysis/`. |
| `integrations/codex/` — only if packaging requires it | Maintained hook/tool packaging pointing to canonical Python code; no copied runtime implementation or installed user settings. |

Exact names may be simplified during implementation. Do not create empty frameworks or move unrelated modules merely to match this table. Do not repurpose `run_state.py`: it owns existing persisted library freshness, not ephemeral invocation state.

### Frozen input boundary

Introduce the smallest interface needed to provide the core with:

- Normalised session input and its recorded coverage.
- Private source/runtime binding and the selected boundary.
- Eligible-work fingerprint and relevant capture/adapter version.
- A source-specific verification operation performed before publication.

Keep `SessionInput` compatibility constructors while migrating callers. The core should not need a new source-specific field whenever another host integration is added. Saved OpenCode/DSH exports remain batch inputs; runtime-bound snapshots become explicit in-session inputs. Remove the OpenCode feedback exception only after this path is tested.

State the verification guarantee accurately. Re-reading Codex's file can detect changed eligible work. Rechecking immutable exported bytes establishes snapshot consistency, not a fresh query of the originating application. Native adapters should verify their selected prefix through the source interface where supported; if a host only supplies an immutable export, document that narrower guarantee. Appends after the frozen boundary must not invalidate an unchanged prefix.

Preserve existing archive/review matching rules. Include capture-affecting adapter version changes in private execution/reuse identity: `implementation_identity()` currently covers Python-side files but not an external native plugin. Transient run identifiers must not affect semantic reuse. If archive metadata requires a new version, retain explicit reading/validation of the older format and recompute incompatible stages rather than silently reusing them. Existing strict formats must not gain unversioned fields.

### Interaction protocol

Add a distinct protocol version, initially `1`; this is independent of the saved-report version. Make the new exchange opt-in through an explicit launcher option or new thin entrypoint. Preserve today's CLI output and Pi's existing `feedback_required`/standard-input handoff by default.

Every event carries `protocol_version`, `run_id`, `event` and a validated event-specific payload. `run_id` is generated by executable code. Events are `started`, `progress`, `feedback_required`, `verify_required`, `completed`, `failed` and `deferred`. Inputs are `feedback`, `verify` and `cancel`. Feedback and source-verification requests have separate request identifiers; replies echo the relevant request and run identifiers. A `verify` reply carries a private refreshed source toward the runner only; it must describe the original session and boundary, not select new work.

Required rules:

- Validate event kinds, versions, fields and ordering; bound message size and buffering. A malformed line is a protocol error, not an ignored possible result.
- Use the canonical `QUESTIONS` definition and feedback validator. The adapter only renders and translates supported typed choices.
- Accept feedback only for the exact pending run/request. Identical duplicate replies return the existing state; conflicting, stale or cross-run replies are rejected. Retries never repeat the interview.
- Emit one terminal event. A missing final event, nonzero child exit or contradictory terminal messages cannot be reported as success. Once publication has committed, retain the committed result and prevent duplicate publication even if result delivery is interrupted.
- Keep analysis and user-wait deadlines separate. Expiry defers without fabricating feedback. Host shutdown, cancellation and broken streams close forms and stop child evaluation before publication where still cancellable.
- Define the publication commit boundary: cancellation before it prevents publication; cancellation after a successful atomic publication returns the committed outcome rather than claiming that no file exists.
- Ordinary events expose public stage/error codes and permitted restricted content only. Source payloads use a private input channel into the runner; they must never be echoed into event streams or raw diagnostics.
- Clear detailed state and release duplicate-run guards on every terminal path. Process loss requires recomputation unless a separately requested compatible private archive exists; a preview alone cannot resume detailed stages.

## Implementation phases

### P0 — Baseline and prove host capabilities

Owner: integration lead. Start the Codex investigation immediately, before dependent adapter work.

- [x] Record baseline branch/revision, relevant host versions, supported source formats and current local changes, including this plan. Preserve unrelated work; do not require a clean checkout, commit or stash merely to begin.
- [x] Record fingerprints for protected Pi-specific paths at the execution baseline; verify they stay unchanged throughout implementation. Check shared-code changes for Pi behaviour compatibility.
- [x] Perform one access preflight, preferring isolated host profiles and fictional sessions. Record any genuine manual prerequisite and continue independent work under the execution contract above.
- [x] Inventory existing tests and the public CLI/Pi exchanges that must remain compatible. Use fictional inputs and fake evaluator responses for repeatable comparisons.
- [x] Prove a Codex path from host-supplied session/turn context to the exact FBN invocation and feedback return. Check correlation across two concurrent conversations, missing context, stale context and parent/subagent boundaries. Merely injecting a path into model context does not satisfy this requirement.
- [x] Prefer a host-owned tool/controller or per-invocation bridge. Require a demonstrated correlation key between hook context and tool execution; do not guess that arbitrary tool metadata is available. Keep binding state in memory, with no shared mutable current-session file.
- [x] Prove DSH's native command, session observation, question ownership and cancellation compose on the target version. Locate the corresponding `command/run` boundary by the receiving command identifier, rather than by the newest log or a guessed active turn.
- [x] Confirm OpenCode's existing runtime metadata, export and form interfaces still work on the target Desktop version. Direct command registration is optional.

Exit: a small fictional capability test and concise evidence for each proposed integration. If Codex cannot reliably bind host context, keep its explicit-file compatibility path and mark native Codex convergence incomplete. Continue independent OpenCode/DSH work; do not weaken the binding requirement or claim all three adapters complete.

### P1 — Shared controller and protocol

Owner: shared-core implementer. Depends on the interface decisions from P0; does not depend on completion of every native adapter.

- [x] Add the small versioned protocol and controller around the existing synchronous workflow and feedback callback.
- [x] Define the states and commit/cancellation behaviour above, including typed answers, explicit skip and idempotent finalisation.
- [x] Reserve duplicate-run ownership before asynchronous waits; keep it scoped to the actual receiving conversation, allowing unrelated chats to run independently.
- [x] Pass cancellation through the runner and evaluator execution path, with bounded cleanup and no private diagnostics.
- [x] Provide neutral pre-feedback presentation data; expose automatic verdicts only after answers or explicit skip in the three migrated adapters.
- [x] Keep old CLI and Pi exchanges unchanged. Add a direct compatibility test before using the protocol in a host.

Exit: protocol/lifecycle tests and existing workflow tests pass; one fictional run completes through each supported transport without changing the restricted record shape.

### P2 — Explicit live capture and freshness

Owner: shared-core implementer, coordinating source-reader changes with adapter owners. Depends on P1's agreed interfaces.

- [x] Introduce the frozen-input boundary and verification operation without creating a second capture or analysis pipeline.
- [x] Represent all three current-session invocations explicitly as in-session runs. Preserve saved-export CLI restrictions and batch feedback behaviour.
- [x] Preserve recorded source metadata, partial coverage, unknown measurements and reader-specific terminal-turn rules.
- [x] Test boundary exclusion, unchanged eligible prefixes after later appends, changed earlier work, and settings changes before publication.
- [x] Preserve archive validation/reuse, review freshness and original record identities. Add adapter/capture identity where it affects reuse.

Exit: old and new paths produce equivalent permitted semantic fields for identical frozen inputs and fake evaluator responses, allowing generated identities and timing of execution to differ. Public report, CLI and batch compatibility tests pass.

### P3 — OpenCode adapter migration

Owner: OpenCode implementer; owns its tool/forms/skill and focused tests. Depends on P1–P2. Can run alongside P4 with disjoint files.

- [x] Keep host-provided `ai.opencode/sessionID`, export identity validation and in-memory export handling. Tool arguments remain save controls only.
- [x] Route execution through the common controller and explicit in-session input, removing the current batch-mode feedback special case.
- [x] Preserve the native grouped form, ordered scores and same-session answer ownership. Apply the shared presentation, skip and cancellation rules.
- [x] Separate evaluator and feedback waiting budgets within the host tool's overall limit. Clean up pending forms on every termination path.
- [x] Check output permission before paid/model work where feasible, and repeat actual write handling at publication because permissions can change.
- [x] Make skill instructions a thin invocation/status layer. Keep the existing tool name and setup until replacement compatibility is established.

Exit: focused tests plus a fictional Desktop smoke test prove source binding, one form, correct saving/no-save, dismissal and cancellation. Native slash-command support is an optional improvement, not a condition for this adapter's convergence.

### P4 — DSH native command adapter

Owner: DSH implementer; owns the native plugin, DSH capture bridge, compatibility skill and focused tests. Depends on P0's DSH capability proof and P1–P2.

- [x] Implement a small native command receiving the exact host agent and command identifier. Obtain the matching session observation and release its resources on completion.
- [x] Freeze the eligible prefix before that command's event. Extend the native-source reader as needed: the existing shell helper assumes an active skill turn and must not be reused with that assumption for native commands.
- [x] Start the shared runner, render all three questions through host-owned question APIs, and return typed answers directly. Preserve rating order and distinguish explicit skip from dismissal.
- [x] Propagate host cancellation/shutdown, protect against duplicate invocations and keep context separated across chats. Use the current host interfaces rather than copying the removed plugin wholesale.
- [x] Preserve save options, early permission checks, generic filenames and evaluator credential behaviour. Do not edit credentials or user profile configuration to make tests pass.
- [x] Keep `inspect/run` available as the documented compatibility path until native verification succeeds. Then remove redundant model-driven orchestration from the preferred skill instructions; retain one canonical Python implementation.

Exit: native adapter tests and a fictional DSH smoke test prove the full command/question/result lifecycle under actual host permissions. Bundled interface availability alone is insufficient.

### P5 — Codex executable integration

Owner: Codex implementer; owns host binding/tool packaging, its thin skill and focused tests. Depends on successful Codex correlation proof in P0 and P1–P2.

- [x] Implement the proven trusted-context handoff, binding session, invocation turn/boundary and controller run. Validate the source header against that binding; reject missing, conflicting, stale or subagent context where unsupported.
- [x] Keep transcript discovery out of model-generated arguments. Never select the newest session, infer identity from chat text or ask the evaluator worker to discover its source.
- [x] Make executable code own process lifecycle, pending feedback and finalisation. Use the target client's supported grouped question interface; the skill supplies invocation guidance and restricted presentation only.
- [x] Retain one active in-memory invocation while the user answers. Prevent answers crossing chats, duplicate publication and accidental recomputation merely to transfer feedback.
- [x] Keep explicitly selected saved-file/batch operation available. If a target client lacks trusted current-session integration, return a clear context-unavailable result and document that compatibility route.
- [x] Keep Codex source integration separate from the existing Codex evaluator transport, preserving exact evaluator/runtime requirements.

Exit: controlled concurrent-chat tests and a fictional native client smoke test demonstrate trustworthy current-session binding, feedback and publication. A successful CLI run with a manually supplied file proves compatibility only.

### P6 — Packaging, documentation and retirement

Owner: integration lead after adapter-focused checks pass.

- [x] Update `README.md` for the resulting behaviour; `docs/architecture.md` for ownership/boundaries; `docs/usage.md` for supported invocation/setup/permissions; and `docs/development.md` for checks and builds.
- [x] Give every new or materially edited behaviour-guiding file a near-top glossary. Keep active guides consistent rather than appending contradictory progress notes.
- [x] Update the canonical portable builder for new Python modules. Include native bridge resources through an explicit inventory where distribution needs them; keep one maintained source and generated archives ignored.
- [x] Add native adapter syntax/type checks to the repository check command. Its current JavaScript syntax inventory covers browser files, not arbitrary native extensions.
- [x] Verify an extracted bundle outside the checkout. Installation/registration instructions must point to real packaged files, without assuming the source checkout is present.
- [x] Remove superseded orchestration only after its preferred replacement is verified. Preserve documented compatibility commands and a reversible route to the previous adapter without changing user data.
- [x] Record concise implementation revision, host versions, checks, live observations and remaining limitations. Mark hosts individually; do not describe a partial migration as three-host completion.

Exit: all completion criteria below hold. Finish with reviewable local changes. Do not request commit, push, personal-profile installation or deployment merely because implementation is complete; perform those only when the user has separately requested or already authorised them.

## Verification matrix and completion criteria

Use behaviour-focused tests for actual source, lifecycle and persistence boundaries. Extend existing tests rather than duplicating the implementation in assertions.

| Area | Required evidence | Existing/proposed tests |
|---|---|---|
| Source ownership | Missing/conflicting context fails before evaluation; two chats cannot exchange sources, questions or results. | Extend `test_opencode_mcp.py`, `test_dsh_local_capture.py`; add Codex binding and common adapter-contract tests. |
| Work boundary | Invocation/control activity excluded; later appends accepted only outside the frozen work; changed eligible work blocks publication. | `test_capture.py`, `test_opencode_capture.py`, `test_dsh_local_capture.py`, `test_dsh_skill.py`, `test_workflow.py`. |
| Feedback | One grouped set; ordered scores; typed mapping; explicit skip accepted; dismissal/input loss unpublished; stale/duplicate/cross-run answers handled. | `test_opencode_forms.py`, `test_workflow.py`, `test_service_cli.py`, new protocol/native-wrapper tests. |
| Lifecycle | Version/order/size checks; nonzero exit, missing/duplicate final result, timeout, shutdown, concurrent invocation and cancellation around publication. | New runner protocol/controller tests and fake-host native adapter tests. |
| Privacy/publication | Fictional private markers absent from ordinary events, chat presentation and unexpected files; default/no-save/private-archive choices remain independent; existing successful output survives failure. | `test_transport.py`, `test_default_saving.py`, `test_workflow.py`, `test_service_cli.py`, privacy checks. |
| Evaluation | Exact source profile used for both stages; mismatch/unavailable runtime fails without substitution; unknown values and separate usage preserved. | `test_config.py`, `test_transport.py`, `test_opencode_go_transport.py`, `test_workflow.py`. |
| Compatibility | CLI, saved exports, browser readers, strict report schemas, reviews and archive freshness stay valid. Pi-specific files remain unchanged and its existing behaviour/exchange still work. Claude source/extracted helpers still work. | Baseline comparison of protected Pi paths; `test_submission.py`, `test_service_cli.py`, `test_bundle.py`, unchanged `test_pi_capture.py`, `tests/claude/test_chat_skill.py`, browser tests; new Pi compatibility coverage belongs in common tests. |

All test filenames above are under `tests/session_analysis/` unless another directory is shown. Native wrapper tests must exercise executable adapter logic using controlled host interfaces and a disposable child process; Python reader tests alone do not verify a native command.

Run focused checks after each bounded change. After shared integration, run the required full gate:

```bash
python3 scripts/check.py
git diff --check
```

The full gate includes Python/browser tests, temporary canonical and Claude builds, privacy checks and maintained syntax checks. Extend it for new native resources and verify extracted packaging independently. Resolve failures attributable to the change before handoff; identify unrelated failures with evidence rather than masking them.

For each supported target host, run disposable conversations containing distinctive fictional work markers. Verify two-chat separation; excluded FBN activity; answered, skipped and dismissed feedback; save and no-save; permission failure; cancellation and shutdown. Record only controlled evidence and public outcomes. Do not use private conversations as convenient smoke-test fixtures.

Automate those cases with controlled test answers and isolated profiles wherever the host supports them. If a required case genuinely needs the user's interaction or a personal-profile change, finish the remaining independent work and prepare the single concrete request described in the goal-mode execution contract. This is an external prerequisite to verify, not a reason to insert approvals between implementation phases.

Keep host-interface tests and real evaluator-access tests separate. At least one controlled end-to-end run per target host must demonstrate the configured evaluation path before claiming that host works live. Fixture tests with a fake evaluator establish integration logic, not model availability or independently verified provider-served model identity.

The implementation is complete when all three adapters meet these gates, all required checks pass, existing data/formats remain compatible, preferred instructions contain only thin host-specific guidance, and no duplicate analysis workflow remains. If a host capability cannot be established, report that host as incomplete with its working compatibility route; do not lower the definition of completion.

## Work allocation and recovery

The shared-core owner controls `workflow.py`, `input.py`, `cli.py`, protocol/controller code and their common tests. OpenCode, DSH and Codex owners control only their integration modules, native resources, thin skills and focused tests. Coordinate shared changes through the core owner; parallel workers must preserve each other's edits.

Sequence: P0 capability work starts first; P1–P2 establish the common boundary; P3–P5 may proceed in parallel once their host gates and common contracts are ready; P6 integrates the result. Keep changes reviewable by responsibility rather than combining source refactoring, host migration and documentation into an inseparable rewrite.

Retain existing entry points during development. An adapter failure must leave previous reports and private data untouched. Roll back the affected integration through source selection, without migrating/deleting data or restoring obsolete duplicate packages. If implementation work needs additional worktrees, use separate branch directories under the project's existing `FBN-demo-worktrees` location.

The design-phase uncertainties were Codex runtime-to-tool correlation and feedback, DSH native composition, OpenCode host limits and adapter identity in archive freshness. Current resolutions and remaining verification are recorded below and in the linked evidence. A capability's documented availability alone never closes its live-operation gate.

## Execution checkpoint

Subsequent interface update: see the [2026-12-03 TypeScript migration](../history/2026-12-03-typescript-harness-entrypoints.md) for the current consistent `.<harness>/extensions/fbn-session-analysis.ts` paths and updated package/check evidence. The completed implementation checkpoint below records the original phase.

Status: implementation and verification complete on 2026-12-02 after the user's resumption. All P0–P6 items and required three-host gates pass. See the [verification record](../history/2026-12-02-common-harness-verification.md) for current evidence and the [pause report](../history/2026-12-02-common-harness-resume-report.md) for the historical handoff.

Branch: `harness-common-implementation-codex-opencode-dsh`; HEAD remains `8dccb3a484f6fb3bba6013fdfbb61ad7437faf94`. Source, tests, docs and the original proposal remain local/uncommitted. Dedicated test clients are closed and owned fixture processes stopped. No commit, push, merge, deployment or agent change to normal-profile registration, credentials, security modes or writable roots was performed. The user's exact-hook review remains valid; no repeated review was required.

Final exact-current gate: `PYTHONDONTWRITEBYTECODE=1 python3 scripts/check.py` exited `0`: 482 Python tests, 100 browser/Node tests, both portable builds, 14 JavaScript syntax checks and zero privacy findings over 244 maintained files/archive contents. Log: `/private/tmp/fbn-common-harness-resumed-closeout-check.log`. The portable `output/build/fbn-session-analysis.zip` has 82 members exactly matching maintained source and manifest; extracted runtime checks pass. Final acceptance and invariant reviews found no remaining implementation gap.

Native evidence: Codex `0.171.0-alpha.13.2` passed two concurrent real-evaluator runs (verified save plus preview) and all five natural-prompt fixture-evaluator lifecycle cases. Structural tool recognition excludes earlier FBN calls while retaining ordinary work; original packet/fingerprint stability and exact installed-host record shape are verified. OpenCode runtime `2.3.2` and DSH `0.2.2-rc.2` passed real configured evaluator/save paths and full native fixture matrices. Successful real evaluator calls were not repeated during close-out. Preferred integrations share the canonical workflow; compatibility commands remain available.

Pi-specific files, tests and shared sections match baseline exactly. Evaluator configuration, submission schema, legacy CLI and launchers remain unchanged. Remaining evidence limits are documented: graphical rendering was not exercised, provider identity is reported rather than independently attested, strict-run fictional transcript archival was unconfirmed, and two earlier Codex preflight permission denials have an unproven cause despite a later passing run with unchanged permissions. These observations are retained without claiming a security change or a cause that was not established.
