# FBN follow-up build plan: one-task fingerprint skill

Archived evidence: paths and version claims describe the earlier layout. See the [current README](../../README.md) and [architecture](../architecture.md).

Written 19 October 2026, Asia/Shanghai (UTC+8). Implementation update: the local skill/helper is now available in [FBN-summary-skill](../../skills/fbn-task-summary/README.md). The original design rationale and estimates below are retained; receiving uploads and pooled interpretation remain future work.

## Glossary

- FBN: FLock Benchmark Network.
- Codex: the agent environment supplying the first version's local conversation records.
- CodexBar: the existing account-usage monitor; its aggregate cost is not attributable task cost.
- Python: the programming language used by the existing parser and proposed helper.
- Harness: the application, instructions, tools, permissions and execution environment surrounding a model; Codex is the first supported harness.
- Skill: reusable instructions and supporting files loaded by the active agent. A skill uses the host's existing permissions and tools.
- Task: one user objective, which can require several messages and configurations.
- Session or chat: one conversation record; it can contain several tasks.
- Turn: one cycle of agent work. Codex's `task_started` and `task_complete` events describe turns, not necessarily complete user objectives.
- Attempt: an effort toward the same objective. A turn, request or configuration change does not by itself establish a new attempt.
- Configuration fingerprint: the known setup used during the task, including reported model, reasoning effort, harness and permission context.
- Usage footprint: interactions, resources, timing and reviewed outcomes associated with that setup.
- Task fingerprint: the configuration fingerprint and usage footprint of exactly one task, retained as separate parts.
- Interaction Lens: classification of follow-ups as correction, clarification, new requirement, exploration or unknown.
- Provenance: where a value came from and how it was produced; it does not prove model identity.
- Coverage: which requested records or fields were available. A known partial total is different from a complete total or measured zero.
- Adapter: code that translates one harness's records into a common format.
- CLI: command-line interface, used here for a small deterministic Python helper.
- JSON / JSONL: structured text data / one JSON record per line.
- Schema: the agreed structure and allowed values of a record.
- Checkpoint: private local state recording which work and skill-control turns have been handled.
- Control turn: a skill invocation or its boundary, feedback and sharing dialogue, excluded from measured task work.
- MCP: Model Context Protocol, an interface for exposing tools to agents; optional for this build.
- API: application programming interface; a receiving FBN API is future work.
- Attestation: independently verifiable evidence of what provider/model actually served a request.

## 1. Recommended direction and scope

Build **`fbn-task-summary`: an explicitly invoked Codex skill backed by a small Python helper**. The helper selects and measures source records; the active agent guides task review and optional feedback. The result is one local JSON file and a concise task pulse in the chat.

The first version is feasible with the existing code. It can capture a useful **partial fingerprint**, rather than a complete reconstruction of the harness. Its central product question is: “For this task and this reported setup, what happened, what resources are known, and did the user find the result acceptable?”

The [19 October direction note](2026-10-19-1602-fbn-session-summary-skill-direction.md), including its 16:09 scope correction, governs this follow-up:

- One invocation summarises one just-finished task. It works for coding, research, writing, data and operational work.
- Capture and review happen inside the existing conversation. There is no background observer or extra inference session.
- Configuration and usage remain separate; unknowns and partial coverage are explicit.
- Satisfaction feedback is optional. User acceptance, experience score and willingness to reuse are distinct answers.
- Save locally and offer an optional redacted file export. A receiving FBN service, authentication, submission deduplication, aggregation and dashboards over submitted summaries remain future work.

The existing companion is a source of reusable parsing and validation code. The six conceptual pages remain design references and future consumers of these records. Extending their analytics is outside this build.

## 2. What was checked

Planning inspection covered `collector/sources.py`, `collector/engine.py`, `collector/observatory.py`, the command entry point, `app/plugin.js`, the original concept scripts and external concept design notes (not shipped in this repository). At that point capture used parser `fbn-local-3`, with only `serve` and `import` CLI commands. The implementation now uses `fbn-local-4` and adds `task-summary`.

Read-only local checks on 19 October established:

1. This running Codex session exposes `CODEX_THREAD_ID` to shell commands, and it resolved to exactly one rollout file. `CODEX_TURN_ID` was absent. This is a useful observed capability, not a documented guarantee for every Codex surface or installation.
2. The current desktop log reports runtime `0.162.0-alpha.2`; the separately installed shell CLI reports `0.153.4`. A shell CLI version must not be substituted for the runtime that performed the task.
3. The current record has model/effort, approval/reviewer, sandbox and permission-profile fields. It also has explicit native usage `turn_id` and `root_turn_id` fields. Two bounded earlier samples from 10 and 13 October also had explicit native usage turn IDs and terminal turn events. Only allowlisted metadata and field presence were inspected or printed.
4. A synthetic probe reproduced a problem relevant to this pivot: after starting a summary turn, a late native usage record explicitly belonging to the preceding work turn is attached by the current parser to the active summary turn. `parse_record()` currently uses `current_turn`, rather than the usage record's explicit `turn_id`. Fix this before claiming reliable exclusion of summary overhead.
5. The parser classifies user follow-ups relative to the entire session. A new task's first message can therefore already be labelled `user_followup`. The summary needs task-relative counts after its boundaries are selected.
6. `Engine.save_feedback()` validates useful fields but also looks up tasks in the companion database and date windows. Reuse its validation rules through a shared pure function; do not make the skill import every recent session or start the server to save feedback.

These checks establish source availability on this workstation and a reproducible parser limitation. They do not establish a finished skill, complete log coverage, permissions on other machines, or provider attestation.

## 3. Carry the earlier concepts into a single-task record

| Earlier concept | Preserve in the skill | Feasibility and limit |
|---|---|---|
| Plugin Companion | Task pulse: setup, turns/follow-ups, tools, tokens, elapsed interval, nature, outcome, reuse and sharing control | Primary interaction reference. Move the short review into the current chat; no embedded panel is required. |
| Interaction Lens | Task-relative follow-ups with separate suggested and reviewed intent | Counts are observable; meaning needs review. Preserve unknown intent. |
| Task Atlas | Category, difficulty, reported configuration, outcome and correction count | All can be represented in one record. Category/configuration comparisons are later interpretation. |
| Value Frontier | Known token resources and elapsed time; explicit missing cost/active-time fields | Token and elapsed axes are feasible. Price and time-to-acceptance axes need additional evidence. |
| Comparison Lab | Ordered configuration segments and source coverage | Retain every known configuration, including unsuccessful/interrupted work inside the task. Mixed tasks stay mixed; no causal winner or complete attempt graph is inferred. |
| Community Experience | Optional 1–10 experience, category, outcome, correction count, reuse and feedback time | Capture one person's answer about one task. A community mean, distribution, unique-participant count or leaderboard needs a future service. |

Use the engine's canonical category and feedback values. Concept labels map as follows:

- `Done` → `accepted` only after explicit user feedback; `Partly done` → `partly_done`.
- `Scope expansion` → `new_requirement`; `Uncertain` → `unknown`.
- `Not sure` / unanswered reuse → `unknown`, distinct from `maybe`.
- A `4+` correction answer is not an exact count of four. Ask for an exact count or retain an unknown count; do not silently alter a median's input.
- “Code repair”, “Research synthesis” and “Document design” are concept examples. Use `coding`, `research` and `writing` respectively; other tasks retain the engine's `data`, `operations`, `other` or `unknown` values.

## 4. Field feasibility

“Available” below means a supported input exists, not that every task contains it. All skill paths in this table still require implementation.

| Fingerprint field | Evidence available to the first version | Decision |
|---|---|---|
| Harness name, host, runtime, provider | Session metadata | Capture reported values. Preserve unknown and host/runtime distinctions. |
| Model and reasoning effort | Per-turn context | Capture an ordered sequence, not just the final setup. Report model labels as reported identity. |
| Permission context | Sandbox type, approval policy, reviewer; newer profile fields where understood | Capture a coarse allowlist. Include reviewer, which the direction note's example schema omits. No local roots or policy bodies in exports. |
| Task boundaries | Exact session/turn identity, previous skill checkpoint, user review | Feasible with confirmation; never choose the newest file merely because its working directory matches. |
| Turn status | Completion and abort events | Record execution status independently of user outcome. Interrupted work can still belong to an accepted task. |
| Task-relative turns and follow-ups | Selected user/turn events | Recompute after selection; exclude the task-start message and skill-control messages. If metadata cannot distinguish injected context from human messages, mark human-message coverage partial instead of claiming an exact count. |
| Observed tool calls | Top-level call names/counts | Feasible. Nested calls inside orchestration arguments and the full enabled inventory remain unknown. Omit raw names from shared output by default. |
| Input, cached input, output, reasoning and total tokens | Native request usage or compatible legacy counter deltas | Reuse deduplication; fix explicit turn attribution. Cached/reasoning fields are subsets, not extra tokens to add to the total. |
| Elapsed time | Selected work-turn start and terminal timestamps | Feasible for a complete interval, including gaps. Otherwise null/partial; not human active time. |
| First-token latency | Optional terminal-event field | Capture only where recorded, with its turn scope. No reconstruction from rough message timestamps. |
| Category, difficulty | User answer; optional active-agent suggestion | No native ground truth. Keep suggested label/source/confidence separate from the reviewed value. |
| Interaction Lens | Reviewed intent per selected follow-up | Native logs do not identify “correction”. An unreviewed follow-up remains unknown. |
| Acceptance, experience, reuse, switch reason | Explicit optional feedback | Feasible. Do not infer satisfaction from completion, silence or output export. A task-level switch answer does not explain every transition. |
| Enabled tools/plugins/skills/instructions and historical versions | Some current-context clues and local files | Partial only. A disabled-plugin list or observed calls cannot establish a full manifest. A snapshot taken after the task does not establish its earlier state. |
| Attempts, hidden retries and delegated work | Some request/root/turn IDs and tool metadata | Incomplete. Expose usage scope and omitted descendant/reviewer work; do not assume each turn or model change is a retry. |
| Test/check results and artifact adoption | Not retained by the current metadata parser | Later typed evidence adapter or separately labelled user/agent report. A test-tool call does not establish a passing result. |
| Human active/idle/repair time; copy/export; manual edits | No reliable native evidence established | Leave unavailable. Optional user-reported repair minutes are possible later, clearly labelled as self-report. |
| Attributable task cost | Task tokens exist; installed CodexBar data supplies aggregate cost | Keep null. Future dated pricing and request attribution can estimate cost, with coverage; neither gives actual billed payment automatically. |
| Served-model attestation | No independent provider proof | Beyond a standalone skill. Local hashes/signatures establish neither served model nor an authentic task history. |

The present parser excludes foreign-thread native usage. The first skill must describe its token scope as selected recorded work in the chosen chat, with descendant/reviewer coverage unknown unless verified. Parent tokens must not be advertised as the complete cost of all delegated work.

## 5. Which proposed quality indicators this enables

The skill records inputs. It does **not** calculate rates, cohort medians or cross-task totals.

| Indicator from earlier designs | Per-task input to retain | First-version support |
|---|---|---|
| Accepted outcome rate | `feedback.outcome` with user source/time | Supported input. Unknown remains unknown. |
| Accepted with little repair | Outcome plus an exact reviewed correction count | Supported input. A later category-specific threshold is an analysis choice. |
| Human correction burden | Explicit correction count and reviewed follow-up intent, separately | Partial: corrective follow-ups, not total manual repair effort. |
| Time to acceptable outcome | Task start plus a distinct user-acceptance event | Not established by turn end or `reviewed_at`. Defer, or add an explicitly confirmed acceptance timestamp later. |
| Failure-driven switch rate | Ordered configurations, same-objective links, reason per transition | Partial. Preserve a task-level reason now and leave unresolved transitions unknown. |
| Outcome durability | Later defect/reopen/revert event and follow-up window | Deferred; an end-of-task invocation cannot observe the future. |
| Willingness to use again | Independent `yes` / `maybe` / `no` answer | Supported input, separate from outcome and experience. |
| Experience score and distribution | Optional 1–10 score, task context, rating time | Supported input; no community population inferred. |
| Cost per accepted task | Attributable priced usage across all relevant attempts, including failures | Deferred. Aggregate cost divided among tasks is not valid attribution. |

## 6. Single-task record and evidence rules

Keep the direction note's proposed `fbn-task-summary-0` and its `task`, `configuration`, `usage`, `nature`, `feedback` and `not_available` groups. Before treating that proposal as a contract, add:

| Addition or correction | Purpose |
|---|---|
| Random summary identifier and revision | Repeated invocation or feedback amendment updates the same measured task rather than creating duplicate tasks. This is local bookkeeping, not a receiving service. |
| Boundary source and reviewed flag | Separate a suggested range from a user-confirmed range. Raw session/turn mappings stay in the private checkpoint. |
| Capture/parser/skill versions and capture cutoff | Make measurement behavior and the exclusion boundary inspectable. |
| Per-field or field-group provenance | Distinguish `observed_log`, `derived`, `agent_suggestion`, `user_feedback`, `unavailable`. Suggestions never overwrite reviewed fields. |
| Ordered configuration segments | Retain setup changes without pretending that a set of model names is a complete attempt history. |
| Resource coverage counts, scope and issues | Use structured known/selected-turn counts and gap reasons; preserve lower bounds and omitted child usage. |
| `permission.reviewer` | Retain the separately recorded approval-reviewer setting. |
| Separate suggested/reviewed interaction labels | Counts derived from suggestions must not appear as user-reviewed corrections. |
| `feedback.recorded_at` / source | Record when an answer was supplied; this is not automatically when acceptance occurred. |
| Explicit unavailable reasons | Use null for missing numeric values. Zero means measured zero. An empty tool map is not proof that tool capture was complete. |
| Local and share projections | Local output can retain permitted tool metadata; the share projection omits tool names and every private source locator by default. |

Do not copy session-wide `issues`, follow-up counts or resources into the task without checking their relevance to the selected range. If an issue's scope cannot be narrowed, label it as session-level context rather than a confirmed defect in this task.

The share projection is a fresh object built from allowed fields. It excludes conversation text, prompts/outputs, reasoning text, tool arguments/results, paths, project names, raw IDs, account identities and instruction bodies. Validate free-form source labels as well as field names; a provider or tool name can itself contain private information. No arbitrary task title is needed in the first export.

A digest can identify a canonical configuration snapshot later. It describes the recorded fields, including unknowns; it is not a quality score or attestation. Keep task identity separate from configuration identity.

## 7. Session selection and task boundaries

Implement this order:

1. Resolve the current chat from an explicit host-provided ID/path, then the observed `CODEX_THREAD_ID` capability where present. Match the rollout's session metadata as well as its filename. Consider configured `CODEX_HOME` and both active/archived source locations.
2. If identity is unavailable or more than one candidate remains, ask for a bounded session selection or explicit file. Working-directory and modification-time matches can suggest candidates but cannot silently choose one.
3. Resolve the invocation's turn in that exact chat. Freeze the selected work-turn IDs ending before the invocation. All invocation, clarification, feedback and share dialogue belongs to the skill's control span.
4. Propose the start after the previous consumed control span, or use a task-start anchor visible to the user/agent. With no reliable anchor, propose a range and require review; do not silently equate the whole chat with one task.
5. Show the range once with dates, elapsed interval, turn count and boundary source. Combine boundary confirmation with the optional feedback questions; explicit ranges already supplied by the user need no redundant confirmation. Ambiguous earlier unfinished objectives require a corrected boundary.
6. Parse sufficient earlier metadata/counter history to establish legacy counter baselines, but aggregate only the selected work turns. Resolve usage and terminal events by explicit turn identity where supplied before falling back to sequence. Resolving a late record must not change the active-turn pointer for subsequent records. An unresolved late record stays unattributed.
7. Read only complete lines. If the preceding work lacks its terminal record, permit one bounded reread or return a clearly partial draft. A late-record refresh can revise the same summary; it cannot extend the selected work range into skill activity.
8. After a successful local save, atomically record both the measured work range and the control-turn span consumed by this run. Feedback/share turns after that save must also be marked as control turns so the next task excludes them. Recover interrupted finalization from a small private journal; do not advance a successful-task cursor on a failed write.
9. With no new work, return or amend the previous summary. Do not summarise the preceding summary or create an empty task.

The first version covers one task in one chat. If the objective continued from another chat, disclose incomplete scope or ask the user to select a bounded segment; do not claim complete multi-chat resource totals.

## 8. Skill and helper responsibilities

```mermaid
flowchart LR
    A[Explicit skill invocation] --> B[Resolve exact chat and work range]
    B --> C[Python metadata parser]
    C --> D[Draft one-task fingerprint]
    D --> E[Boundary review and optional feedback]
    E --> F[Local JSON and task pulse]
    F --> G[Optional redacted file export]
```

The skill describes the workflow, asks compact questions and explains missing evidence. The helper performs record selection, counting, validation and atomic writes. This is why an instruction-only skill is insufficient for trustworthy token accounting, while a continuously running collector is unnecessary.

Suggested implementation ownership, executed sequentially unless separately delegated:

| Files | Responsibility |
|---|---|
| `collector/sources.py` | Correct explicit native usage-turn attribution while preserving deduplication and metadata privacy. |
| New `collector/task_summary.py` | Pure one-task projection, coverage, configuration segments and share allowlist. |
| New shared feedback-validation module; `collector/engine.py` | Extract existing enum/number validation without requiring companion task/database discovery. Preserve current form behavior. |
| New `collector/skill_state.py` | Private task/control checkpoints, repeat-run handling and crash recovery. |
| `collector/__main__.py` | New `task-summary` subcommand; never call the broad `Engine.refresh()` path, CodexBar or the server for this command. |
| `FBN-summary-skill/` (user-selected destination) | `SKILL.md`, `agents/openai.yaml`, standalone helper, usage guide, fictional examples, tests and generated bundle. Keep a near-top glossary in behavior-guiding files. |
| New packaging helper, if needed | Bundle the maintained parser/summary modules into a self-contained skill artifact; do not hand-maintain a second parser or depend on the developer's absolute checkout path. |
| Focused tests under `tests/` | Boundaries, usage attribution, persistence, feedback and privacy checks. |

Continue with Python 3.9+ and the standard library. The existing source code is the maintained implementation; the distribution bundle is generated from it. A fresh extracted bundle must run without this repository, CodexBar, a web server or another model call.

Use explicit invocation, for example `$fbn-task-summary`, with `policy.allow_implicit_invocation: false` in `agents/openai.yaml` where supported. The direction note's `/fbn-task-summary` is illustrative; do not advertise a custom slash command without testing it in the target host. Codex documents skill invocation, discovery and this opt-in policy in [Build skills](https://learn.chatgpt.com/docs/build-skills).

Default prototype storage is the repository's already-ignored `data/local/task-summaries/`, with private checkpoints under `data/local/`. For use from another project, accept a configured private writable output directory. Do not save records inside the installed skill folder, assume that a random project's folders are ignored, or require user-home write access for every invocation.

Do not add MCP merely for packaging. A future tool wrapper can replace shell execution if needed. Documented App Server methods such as `thread/read` and paged history reads offer an alternative where a compatible client exposes them; they do not establish that a skill can subscribe to all existing desktop chats. Compatibility with the installed older shell CLI is untested. No new inference turn, resume or fork is needed for read-only capture. See [Codex App Server](https://learn.chatgpt.com/docs/app-server).

## 9. Approval and information-access blockers

| Action or dependency | What is required | Effect on this build |
|---|---|---|
| Invoke a skill | Host discovers/loads it; user explicitly invokes it | No privileged host API is inherently required. Managed skill restrictions can still block loading. |
| Read this chat's local log | File access to the exact selected log | Succeeded in this session without escalation. Other sandbox profiles may deny it. If logs are absent, disabled or on another machine, the skill cannot reconstruct exact telemetry. |
| Run Python and save local JSON | Shell execution and an allowed writable output folder | Feasible here. A shell-disabled host needs a supported tool adapter; a read-only output environment needs an allowed destination or a preview-only result. |
| Install into a user skill folder or protected project instruction folder | Write access outside ordinary project output, potentially an approval or administrator policy | Installation can need an exception. Stage the bundle in ordinary repository files first and test the host's actual discovery path. Installation permission is separate from capture permission. |
| Suggest semantic labels | Permission to use the active model's visible conversation context | Optional. Metadata-only/manual feedback works without it. The current hosted model is not an on-device classifier; “local file output” does not make semantic processing device-only. |
| Upload or send a summary | Explicit destination/payload authorization, network access and eventually a receiver/authentication contract | Not implemented in this scope. Export a redacted file instead. Future sharing can face a separate network or connector approval even after user consent. |
| Observe UI adoption, edits or active time | New app-specific data source and its access controls | Deferred. Browser/Computer Use permissions are unnecessary for the basic skill and remain separate if introduced later. |
| Run in cloud/another harness | Accessible records and a tested adapter in that execution environment | A skill file is portable; source visibility is not. Claude Code, Cursor and remote Codex environments are unsupported until inspected and tested. |

Sandbox boundaries, approval policy and approval reviewer are separate controls. Auto-review can review an exception; it does not grant file/network access or replace Computer Use app approval. A skill cannot bypass managed policy. These distinctions are documented in [Sandbox](https://learn.chatgpt.com/docs/sandboxing), [Auto-review](https://learn.chatgpt.com/docs/sandboxing/auto-review) and [Agent approvals & security](https://learn.chatgpt.com/docs/agent-approvals-security).

No broad Full access setting is a prerequisite for this local capture design. If a required operation is denied, retain the usable local/preview path and explain the particular missing capability. More approval cannot supply information that the harness never recorded.

Two important information limits remain even with all file permissions:

- The agent's visible context can be compacted or incomplete. It cannot be treated as an exact transcript, token ledger or historical enabled-skill manifest. Use it only for labelled suggestions.
- Native metadata is a report from the harness. It does not supply true human activity, hidden provider retries, an immutable complete configuration history or independent proof of the served model.

For content handling, use metadata and manual labels by default. Optional suggestions may use context already available to the active agent after the user enables that mode; do not read and send the complete raw rollout to another model. If device-only semantics becomes a requirement, investigate a separate on-device classifier as a later capability.

## 10. Follow-up implementation slices

Estimates assume one developer, the existing Python code, and this workstation's local Codex access. They are planning estimates, not measured delivery times or approval stages.

| Order | Deliverable | Focused completion evidence | Estimate |
|---|---|---|---|
| 0 | Exact chat resolution and frozen work range; explicit usage-turn fix | Two chats in the same folder cannot be confused; late work usage remains attributed to work after the summary starts | 0.5–1 day |
| 1 | One-task schema, projection and `task-summary` CLI; shared validation | A completed bounded task yields one JSON file with known/unknown coverage and no cohort metrics; no server/CodexBar/extra inference runs | 1 day |
| 2 | Checkpoint/control-turn handling, amendments and partial records | Two tasks in one chat yield two disjoint summaries; rerun without new work returns the same task; restart/write failure does not lose the boundary | 0.5–1 day |
| 3 | Skill instructions, one compact review, optional feedback and self-contained bundle | Fresh bundle works from another working directory; skipped feedback remains unknown; explicit invocation works in the installed host | 0.5–1 day |
| 4 | Task pulse, redacted file export, demo direction copy and handoff | Exact share file can be reviewed without network access; fictional/personal examples remain distinct; existing concepts remain available | 0.5 day |

Allow approximately **3–5 focused development days** for this bounded version. Source-format or host-installation incompatibility can extend that range; use a partial/manual mode to learn from the workflow while resolving it. Building a receiver, community analytics, complete manifests or other harness adapters requires separate estimates.

For slice 4, update the demo's workflow and capability copy toward **invoke → capture and review one task → save/export**. Relevant files are `app/workflow.html`, `app/plugin.js` and their supporting text, plus `README.md`. Keep the original `../conceptual-design/` gallery unchanged. The dashboard continues to explain future interpretation, with existing illustrative examples retained; this change must not claim a working summary-upload pipeline.

## 11. Acceptance checks that matter

Use fictional records for automated regressions and one explicitly selected completed local task for the final manual comparison. Keep personal outputs ignored.

1. **Identity and scope:** simultaneous chats sharing a working directory; first task, later task, unclear start and repeated invocation. Require selection when identity or boundaries remain ambiguous.
2. **Summary overhead:** invocation, feedback and share dialogue never enters this or the next task's turns, tools, elapsed interval or tokens. A skill cannot summarise its own prior run as new work.
3. **Token correctness:** explicit late-turn usage, duplicate/conflicting requests, legacy baselines/resets, missing usage, cached/reasoning subsets and child-thread exclusions. Compare the selected total against independently inspected source records.
4. **Status and timing:** completed, interrupted, active and trailing-incomplete records. Incomplete intervals remain null/partial; completed is not accepted.
5. **Persistence:** atomic file/state writes, interruption during finalization, safe restart and amendment of the same task. Do not mutate source logs or the companion's existing feedback.
6. **Feedback meaning:** optional answers remain unknown; exact correction counts differ from suggestion counts; category/intent mapping is canonical; experience, reuse and outcome remain separate.
7. **Privacy and export:** source text, paths, identities, arguments, tool names and adversarial free-form source labels cannot leak into shared output. A local save performs no network action. No across-task metrics enter the record.
8. **Packaging and real use:** extracted skill runs without repository imports or CodexBar, on the supported Python version; one invocation produces a readable pulse and a valid file for a real task. Record actual host/version and any prompts encountered.

Run existing parser tests after the attribution fix and relevant feedback tests after extracting validation. Broaden verification only if shared behavior changes or a failure warrants it. A documentation/copy-only change needs link/content checks; any changed demo interaction also gets one focused browser check.

## 12. Decisions and remaining blockers

Proceed with these reversible defaults:

- Codex on the local workstation first; explicitly invoked, one task in one chat.
- Interaction Lens means the established follow-up intent axis. A wider “goal type” lens can be added later, but is not silently invented as a measured field.
- Use the last consumed skill-control span to propose the next task's start, then confirm the range once. No automatic “newest chat in this folder” selection.
- Metadata/manual mode is sufficient to use the skill. Suggested labels are an optional mode with clear provenance.
- Save locally; optional export only. There is no upload endpoint or submission/aggregation implementation in this scope.

The immediate engineering blockers are reliable identity/boundaries, explicit turn attribution and exclusion of every skill-control turn. They are addressable locally and should be proven before packaging. Restricted/missing logs or disabled command execution are environment blockers, with a degraded manual/preview mode. Complete manifests, active time, actual task billing, future defects and served-model proof are information gaps that this skill alone cannot remove.

## Implementation outcome — 19 October

All five local slices are implemented in [FBN-summary-skill](../../skills/fbn-task-summary/README.md). The bundle contains the maintained parser/helper code, instructions, invocation metadata, examples, tests and a portable ZIP. The repository command is `python3 -m collector task-summary`; the standalone entry point is `FBN-summary-skill/scripts/fbn_summary.py`.

Verification: 28 skill behavior tests, 26 existing companion tests, skill metadata validation, exact bundle checksum checks and a complete extracted-archive flow on Python 3.9.6 passed. A draft of one completed local task matched an independent ledger of 17 native request records, leaving personal feedback and boundary review unknown. Updated workflow/capability copy passed a focused browser check with no console errors or horizontal overflow. The temporary fictional-data server was stopped.

No source logs, user-level skill discovery, model settings, upload destination or deployment were changed. Native selector installation is separate from the saved direct-path skill; receiving infrastructure, pooled analytics and unsupported harness adapters remain outside this implementation.
