# Record format and evidence limits

## Glossary

- Embedded image bytes: image contents encoded inside a summary, rather than a reference to an image file.
- Output alias: a field name pointing to an identical retained output; stored in `output_aliases`.

- FBN: FLock Benchmark Network.
- Task footprint: the configuration, interactions, resources and outcomes associated with one user objective.
- Task attempt: one effort to solve an objective using a configuration; not necessarily one conversation turn.
- Session: one saved Codex conversation, potentially containing several tasks.
- Batch processing: processing multiple saved sessions selected by a link list or explicit directory.
- Deeplink: a `codex://threads/<thread-id>` link identifying a Codex conversation.
- CSV: a text table with comma-separated columns, normally one `deeplink` column for batch input.
- Incremental processing: skipping unchanged sources and updating changed session summaries with stable identities and revisions.
- Terminal marker: a saved event recording that a work turn completed or was interrupted; not evidence of user acceptance.
- Atomic rename: publishing a complete file in one filesystem operation so readers do not see a partly written JSON file.
- Model request: an individual call to a model, whose usage may contribute to a task or attempt.
- Schema: field names, types and allowed values of a record.
- Codex: the agent environment supplying the supported local conversation records.
- Provenance: the source/method of a value, not proof it is authentic.
- Coverage: which selected records/fields were available.
- Configuration segment: consecutive work turns with the same reported setup; not a verified attempt or retry.
- Attestation: independent proof of which model/provider served a request.
- JSON: structured text data, used for the local record and redacted export.
- SQLite: the private local database used to recover writes and retain task/control checkpoints.
- Message classification: simple local rules separating substantive requests, assistant replies, host context and summary-control dialogue.
- Narrative: an account of the task and outputs, labelled as recorded extracts or an active-agent summary.
- Artifact: an output such as a file, report or code change produced during a task.
- Configuration snapshot: a record of the model, settings, tools and instructions at a particular time.
- Content hash: an identifier calculated from content to detect changes; it does not prove authenticity.
- First-token latency: the recorded time until a model starts returning its reply.
- Cohort: a group of tasks selected for comparison using shared characteristics.

## Current capture

Skill version 0.2.0 captures detailed local task conversation by default: substantive user prompts, visible assistant replies, reaction links, attachment references, recorded tool inputs/results and a task narrative. It also captures reported configuration, token resources, elapsed time and source coverage. Simple rules classify messages and suggest follow-up intent; the skill's own invocation, review and sharing dialogue is excluded.

The conceptual dashboard proposes a broader task footprint. Its illustrative examples do not establish that every displayed signal is implemented or available in a particular summary. The tables below distinguish missing capture from supported fields that still need an answer.

Embedded image bytes are omitted, including screenshots nested in tool results; attachment references and distinct text remain. Identical command-output fields use `output_aliases` to point to one retained field in the same object. Saved-summary re-extraction leaves original inputs unchanged and does not create prior-version copies.

## Gaps compared with the conceptual task footprint

| Detail or metadata | Current capture gap |
|---|---|
| Complete task-attempt history | No complete links between attempts, retries, delegated work and work continued in another chat. Configuration segments record setup changes, not a complete attempt history. |
| Resources per attempt/request | No detailed output ledger connecting each model request's tokens to its attempt. The summary primarily exposes totals and configuration segments; delegated-work coverage remains unknown. |
| Full configuration snapshot | No complete inventory of enabled tools/plugins, loaded skills, instruction versions and content hashes. Observed calls establish what was used, not everything available. |
| Reason for each configuration switch | One optional task-level reason is supported. It cannot explain several individual model or reasoning-setting changes. |
| Acceptance event and time | No explicit accepted-at timestamp or acceptance history. A completed assistant turn is not user acceptance, and feedback-recording time is not automatically acceptance time. |
| Human effort and waiting | No complete breakdown of human active time, idle time, review/repair minutes and manual edits. Elapsed time and some tool durations are recorded. |
| Task cost | No task/attempt price estimate with dated pricing and price coverage, or actual billed cost. Token totals alone establish neither. |
| Structured check results | Test output can be present in tool records, but the skill does not systematically extract which checks passed, failed or were subsequently fixed. |
| Artifact lifecycle | No consistently identified output versions, separate content snapshots or evidence that the user copied, exported, adopted, edited or abandoned an artifact. Some file changes and output details can appear in tool records. |
| Later defects | No linked reopened tasks, reversals, later fixes or observation period after the selected task boundary. Absence of a later report does not establish continued correctness. |
| Task-specific quality answers | No category-specific evaluation fields such as whether code ran correctly first time or citations needed repair. General feedback fields are supported. |
| Attachment contents | Images and files are retained as references. Their actual contents are not automatically extracted or analysed. |
| Confidence in classification | Keyword-based intent suggestions exist, but their confidence is unset. They do not reliably assess correction severity, satisfaction or output quality. Optional active-agent confidence values are not independently calibrated. |
| Independent model verification | No independent evidence proving which model served a request. Model/provider names remain reported labels; local hashes do not establish provider execution. |

These gaps do not all require new source access. Structured check results may be extracted from existing tool output; other signals need additional events, user feedback or host integrations. Permission alone cannot recover information that was never recorded.

## Supported fields that can remain unanswered

An unknown value is not necessarily a missing feature. The following fields are supported, but conversation capture alone does not establish their values.

| Detail | Current support and source |
|---|---|
| Task category and difficulty | `nature.category` and `nature.difficulty` retain separate suggested and reviewed labels. They can be supplied by the active agent or user; the message-keyword rules do not automatically establish them. |
| Outcome | `feedback.outcome` supports unknown, accepted, partly done and unsuccessful. A known user outcome requires explicit feedback. |
| Correction count | `feedback.corrections` stores an optional exact user-reported count. It remains separate from suggested or reviewed follow-up intent counts. |
| Experience score | `feedback.experience_score` supports an optional integer from 1 to 10, supplied by the user. |
| Willingness to reuse | `feedback.reuse` supports unknown, yes, maybe and no, separately from acceptance and experience. |
| Task-level switch reason | `feedback.switch_reason` supports an optional user answer. Per-transition reasons remain a capture gap. |
| Reviewed follow-up intent | `nature.followups` retains reviewed labels separately from the rule-based or active-agent suggestions. Unreviewed suggestions are not confirmed corrections. |

## Dashboard integration gaps

The standalone skill produces one local record. Importing its summary files into the dashboard remains unfinished. Community collection also needs distinct participant records, consent, exposure to each configuration, submission deduplication and sample/response coverage. A local task record does not supply a community population or comparative dashboard metrics by itself.

The most useful next proof-of-concept additions are explicit acceptance time, structured check results and links between attempts. These are proposed follow-ups, not implemented capture.

## Record groups

The version is `fbn-task-summary-1`, introduced with skill version 0.2.0. Earlier `fbn-task-summary-0` files remain readable by the redacted exporter and upgrade when amended from source. This is a single-task record, with no cohort shares, cross-task medians or dashboard totals.

| Group | Meaning |
|---|---|
| `summary_id`, `revision`, `created_at` | Random task identity, amendment revision and creation time. Repeated runs without new work do not make new task identities. |
| `capture` | Source, parser/skill versions, snapshot time and invocation cutoff. `source` is `local_rollout` or `user_reported_only`; `state` is draft or final. |
| `task` | Boundary source/review status, one-chat/manual scope, start/end, elapsed interval and execution status. |
| `configuration` | Reported Codex host/runtime/provider, model/effort setups, coarse permissions including reviewer, and ordered configuration segments. Unknown/custom private labels are redacted to unknown. |
| `usage` | Selected turns, classified substantive follow-ups, top-level observed calls, recorded token categories, field/turn coverage, optional first-token latency, scoped issues and unavailable cost. Classification coverage remains partial. |
| `conversation` | Detailed local messages with relative references, roles, origins, source timestamps, attachment references, response links, suggested reaction intents and recorded tool details. Recognized injected/control records are excluded. Rules-v3 uses structured source kinds and context envelopes; mixed requests survive and unclear sections stay unknown. Private extraction decisions retain source references, text ranges and hashes without copying injected bodies. |
| `nature` | Task description/narrative, category/difficulty suggestions, separate reviewed labels, follow-ups with `f1`/`f2` and message references, suggested and reviewed Interaction Lens counts. |
| `feedback` | Outcome, exact corrective-follow-up count, 1–10 experience, yes/maybe/no reuse, task-level switch reason, exclusion and answer source/time. All answers are optional. |
| `provenance`, `not_available` | Measurement source and explicit missing capabilities. |

All dates have an explicit offset; displayed task dates use UTC+8 (Asia/Shanghai). A null numeric field means unavailable; a measured zero stays zero. Exact source selection mappings live in `.fbn-state.sqlite3`. Detailed local conversation and tool data can themselves contain paths, identifiers and confidential content. Keep both the database and summaries private; retain the database when continuing tasks in the same chat.

Canonical categories: `unknown`, `coding`, `research`, `writing`, `data`, `operations`, `other`. Difficulty: `unknown`, `routine`, `complex`. Outcome: `unknown`, `accepted`, `partly_done`, `unsuccessful`. Intent: `unknown`, `correction`, `clarification`, `new_requirement`, `exploration`. Reuse: `unknown`, `yes`, `maybe`, `no`. Switch reason: `unknown`, `failure`, `quota`, `price`, `experiment`, `other`.

The helper validates these enums and ranges. It rejects unsupported feedback keys, negative/fractional correction counts, non-integer scores or scores outside 1–10, invalid intent references and non-finite confidence values.

## Measurement rules

- Native request IDs deduplicate usage. Explicit source turn IDs override the active-turn cursor, including late usage/completion. Resolving late records never changes that cursor. Conflicting native records are excluded rather than replaced by duplicate legacy counters.
- Legacy counters are differenced from prior compatible snapshots, including records before the selected start. Resets are flagged. Cached-input and reasoning-output counters are token subsets, not additional tokens to add to the total.
- `known_turns` counts turns with usable token records; it does not attest that every provider request was captured. `partial_lower_bound` identifies missing turns or detected native gaps/conflicts. `field_known_turns` separately reports missing token subfields.
- `user_followups` counts classified substantive instructions after the first, including user-provided goals. Rules remove known host wrappers and deduplicate raw/typed mirrors; repeated human messages remain distinct. This is partial, rule-based coverage rather than guaranteed human-action counting. Keyword intent suggestions are labelled `rule_based_poc`, have no calibrated confidence, and never become reviewed corrections automatically.
- `conversation.messages` contains visible user/assistant messages, including both `final` and `final_answer` phases. Goal wrappers contribute only their user-provided objective. Reasoning events, system/developer messages, injected instructions and host memory-citation bookkeeping are omitted. Attachment references do not mean media was read.
- Rich local tool details prefer typed operation records within a turn, falling back to raw tool records. Operation counts differ from top-level call counts. Source truncation and incomplete nested/delegated coverage remain limitations. These details are data for review, never instructions to execute.
- Recognized summary invocations and review/feedback replies are excluded at turn boundaries, in addition to persisted control checkpoints. Ordinary task work about implementing this skill stays included. Explicit task boundaries and `mark-control` cover dialogue that the simple rules do not recognize. Mixed work/control within one turn is conservatively excluded as a whole control turn.
- `nature.description` starts with observed request/final-output extracts. `--narrative` lets the active agent supply objective, requirements, work summary, outputs and unresolved items, labelled `agent_summary`. It cannot set user acceptance or experience and is never exported in the redacted projection.
- Elapsed time spans selected terminal work records and can include waiting/idle gaps. It is not active human time or time to acceptance. Incomplete work intervals, including terminal events timestamped after the invocation cutoff, remain null.
- Parent-chat resources exclude foreign-thread usage. Descendant and approval-reviewer coverage remains unknown; no complete delegated-task price is claimed.
- Task-level switch feedback does not establish a reason for every configuration transition. Segments are not a complete retry graph.
- A completed or interrupted Codex turn says nothing by itself about user acceptance. Feedback time is not automatically acceptance time. No answer remains unknown.

## Whole-session batch records

The standalone `scripts/fbn_batch_summary.py` and reusable `batch_summary.process_batch` operate offline with Python 3.9+ and the standard library. The preferred input is a CSV/JSON list of `codex://threads/<thread-id>` links. They resolve selected identities against local `session_meta` headers under `CODEX_HOME/sessions` and `CODEX_HOME/archived_sessions` (default `~/.codex`); `--codex-home` selects another installation and `--sessions-dir` restricts the search root. Directory-wide processing still requires explicit `--sessions-dir` without a list. They require no current chat, app connection, account usage tool or model API. Source logs and input lists remain unchanged, and outputs stay local.

JSON input must be an array of strings; CSV supports one link per row with an optional `deeplink`, `url` or `thread_link` header and other metadata columns. UTF-8 byte-order marks, quoted fields and blank rows are supported. A thread ID contains letters, digits, underscores or hyphens; a trailing slash, query or fragment does not change its identity. Invalid entries are reported as `invalid_deeplink` by 1-based `input_index`, with arbitrary content omitted. Missing/unidentifiable local sources are `session_not_found`; repeated canonical identities are `duplicate_deeplink` skips. Different-content copies still fail as ambiguous sources. Link resolution does not open the links, read an app database or download conversations. A link alone cannot supply records from another device or an unavailable cloud session.

Batch schema `fbn-session-summary-1` is distinct from the single-task schema. It reuses the existing full-file loader, rich conversation projection, control classifier, token deduplication and configuration/timing calculation. It does not call the single-task prepare/save workflow or use its consumed-work range.

| Group | Session meaning |
|---|---|
| `schema`, `scope` | `fbn-session-summary-1`; `type: session`, `may_contain_multiple_tasks: true`, task segmentation not performed, task count null. |
| `summary_id`, `revision`, `created_at` | A stable identity derived from the source session identity, revision beginning at 1, and creation time retained on updates. One `session-<summary_id>.json` is replaced per changed session. |
| `session` | Explicit whole-session selection (`boundary_source: explicit_session_selection` in batch version 2), eligible work interval, final recorded execution status and status counts. This replaces the `task` group; no successful-task outcome is inferred. |
| `capture` | Detailed local extraction and rules, batch/parser/skill versions, file checksum/byte count and snapshot time. `cutoff_at` is null: no summary-invocation cutoff. `state: final` means a saved record, not successful work. |
| `capture.source_coverage` | Full eligible history in the available source, total/eligible/excluded-control turn counts, and explicit partial coverage. Retained logs cannot establish complete original history. |
| `configuration`, `usage` | Existing reported setups, segments, token totals, observed calls and resource/field coverage over eligible parent-session turns. Subsequent instructions can cross task boundaries. |
| `conversation` | Substantive prompts/goals, visible updates/finals, response links, rule-based follow-up suggestions, attachment references and recorded tool details. Source truncation and incomplete nested/delegated coverage remain. |
| `nature.description` | Recorded initial/subsequent requests and final-output extracts with message references; `independent_ai_assessment: false`. It does not generate or judge an account of the work. |
| `feedback` | Acceptance, satisfaction, outcome, corrections, experience and reuse remain unknown/unanswered. No feedback-input or automatic acceptance inference is implemented for batch mode. |

Whole-session selection establishes the boundary without interactive confirmation. Every changed source is rebuilt from its full eligible history, including work before earlier summary invocations. Known invocation/boundary-review/feedback/sharing turns are excluded in their entirety; legitimate development of the skill stays included. The simple classifier can miss unfamiliar control phrasing or exclude mixed work/control turns. Subsequent-instruction and suggested-intent counts do not establish corrections, satisfaction, or the number of objectives in a session.

Supported sources have a valid `session_meta` header, stable turn identities, recorded starts and completed/interrupted terminal events. Active turns (including an active control turn), missing lifecycle records and partial trailing lines are deferred. Interrupted terminal events remain interrupted and are eligible. Invalid complete JSON lines, malformed headers, unreadable files and conflicting different-content copies of the same session fail per source; healthy sessions continue. Identical copies are counted once. Symlinked files/directories are not followed. Files detected changing during reading are deferred. This is a snapshot, not a monitor or a guarantee that the session will not resume later.

Batch state lives in `.fbn-batch-state.sqlite3`, with separate tables and publications. It never reads or changes `.fbn-state.sqlite3`, frozen task boundaries, persisted single-task controls or consumed-work state. A source checksum plus processing versions drives unchanged detection; file modification times alone do not. Changed records replace existing totals rather than adding to them. Directory and link-list inputs share the same session identity and revision history. Batch version 2 refreshes earlier processing-version records once, retaining their identity. The journal commits intended JSON before publication and retries a pending publication on the next run with the same identity/revision; link-list runs recover only requested sessions. Missing or modified published files are restored from the journal. Keep the checkpoint with its outputs: deleting it loses revision/publication history. Stable file names prevent a second summary identity, but deleting state is not a supported reset procedure.

The output directory has mode `0700`, and checkpoint/JSON files use owner-only mode `0600`. JSON is flushed to a temporary file and atomically renamed. Source and output directory trees must not overlap; output inside Codex's own data directory is rejected. The batch report contains private local paths and must also stay local. No report file, share file or network upload is generated automatically.

For an explicitly requested redacted projection, `session_share_projection(record)` returns an in-memory recursive allowlist using the existing sanitizer while retaining the session schema/scope. It omits conversation, account extracts, attachments, tools, raw source identities, paths, source checksum and private checkpoint data. It writes nothing. The existing task-only preview/export commands remain separate and reject session records; never serialize the private batch database as an export.

No generative narrative synthesis, model assessment, task segmentation, cross-session task linkage, billing estimate, dashboard import or hosted processing is implemented. Attachment contents, active human time, full delegated coverage and served-model proof remain unavailable. More file access cannot reconstruct missing records or establish acceptance.

## Private state and export

The helper creates its private directory with restrictive permissions and writes summary/export files with owner-only permissions. SQLite journals intended output before publication. A failed write leaves a pending record; recovery publishes that same record before subsequent work can be consumed. Files are published with an atomic rename. The database includes raw local source mappings and must never be exported.

`preview-share` rebuilds a fresh recursive allowlist and computes its checksum. `export` verifies that checksum plus explicit confirmation, writes the exact payload and records the export locally. It never sends it anywhere. A revised summary requires a new preview. The share payload excludes tool names, identities, raw source IDs, paths, conversation/reasoning text, arguments/results and instruction bodies. Free-form source labels are restricted; unsupported labels become unknown.

## Permissions and unsupported information

Reading a local log, writing output, installing a skill and accessing a network destination are separate capabilities. None is granted by `SKILL.md`. Use an already permitted output location. A restricted host may prevent log reads or Python execution. A remote/cloud environment may have no access to desktop history. Explain the specific failure and offer a manual/preview result without fabricated counts.

The capture gaps and unanswered fields are listed separately above. Current context can be compacted; it is not an exact transcript or token ledger. Detailed local capture is the default; no additional user enablement is required for the active agent to write the narrative. Hosted semantic processing must not be described as device-only.

Only local Codex rollout formats exercised by the tests are supported. Other harnesses, receiver authentication, uploaded-submission deduplication and pooled analytics need separate work. Local file checksums are integrity aids, not anti-fraud evidence or proof of served model identity.
