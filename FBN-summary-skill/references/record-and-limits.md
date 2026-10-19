# Record format and evidence limits

## Glossary

- Schema: field names, types and allowed values of a record.
- Codex: the agent environment supplying the supported local conversation records.
- Provenance: the source/method of a value, not proof it is authentic.
- Coverage: which selected records/fields were available.
- Configuration segment: consecutive work turns with the same reported setup; not a verified attempt or retry.
- Attestation: independent proof of which model/provider served a request.
- JSON: structured text data, used for the local record and redacted export.
- SQLite: the private local database used to recover writes and retain task/control checkpoints.

## Record groups

The version is `fbn-task-summary-0`. This is a single-task record, with no cohort shares, cross-task medians or dashboard totals.

| Group | Meaning |
|---|---|
| `summary_id`, `revision`, `created_at` | Random task identity, amendment revision and creation time. Repeated runs without new work do not make new task identities. |
| `capture` | Source, parser/skill versions, snapshot time and invocation cutoff. `source` is `local_rollout` or `user_reported_only`; `state` is draft or final. |
| `task` | Boundary source/review status, one-chat/manual scope, start/end, elapsed interval and execution status. |
| `configuration` | Reported Codex host/runtime/provider, model/effort setups, coarse permissions including reviewer, and ordered configuration segments. Unknown/custom private labels are redacted to unknown. |
| `usage` | Selected turns, logged user-role follow-ups, top-level observed calls, recorded token categories, field/turn coverage, optional first-token latency, scoped issues and unavailable cost. Local files may contain safe tool identifiers; share files never do. |
| `nature` | Category/difficulty suggestions with confidence/source, separate reviewed labels, follow-ups with `f1`/`f2` references, and reviewed Interaction Lens counts. |
| `feedback` | Outcome, exact corrective-follow-up count, 1–10 experience, yes/maybe/no reuse, task-level switch reason, exclusion and answer source/time. All answers are optional. |
| `provenance`, `not_available` | Measurement source and explicit missing capabilities. |

All dates have an explicit offset; displayed task dates use UTC+8 (Asia/Shanghai). A null numeric field means unavailable; a measured zero stays zero. The original source's paths and raw identifiers live only in `.fbn-state.sqlite3`, not in summary JSON. Keep that database private and retain it if continuing tasks in the same chat.

Canonical categories: `unknown`, `coding`, `research`, `writing`, `data`, `operations`, `other`. Difficulty: `unknown`, `routine`, `complex`. Outcome: `unknown`, `accepted`, `partly_done`, `unsuccessful`. Intent: `unknown`, `correction`, `clarification`, `new_requirement`, `exploration`. Reuse: `unknown`, `yes`, `maybe`, `no`. Switch reason: `unknown`, `failure`, `quota`, `price`, `experiment`, `other`.

The helper validates these enums and ranges. It rejects unsupported feedback keys, negative/fractional correction counts, non-integer scores or scores outside 1–10, invalid intent references and non-finite confidence values.

## Measurement rules

- Native request IDs deduplicate usage. Explicit source turn IDs override the active-turn cursor, including late usage/completion. Resolving late records never changes that cursor. Conflicting native records are excluded rather than replaced by duplicate legacy counters.
- Legacy counters are differenced from prior compatible snapshots, including records before the selected start. Resets are flagged. Cached-input and reasoning-output counters are token subsets, not additional tokens to add to the total.
- `known_turns` counts turns with usable token records; it does not attest that every provider request was captured. `partial_lower_bound` identifies missing turns or detected native gaps/conflicts. `field_known_turns` separately reports missing token subfields.
- `user_followups` counts retained user-role records after the first selected message, not verified human actions. Injected context is not reliably distinguishable from metadata alone. Reviewed intent and the user's independent correction count remain separate.
- Elapsed time spans selected terminal work records and can include waiting/idle gaps. It is not active human time or time to acceptance. Incomplete work intervals, including terminal events timestamped after the invocation cutoff, remain null.
- Parent-chat resources exclude foreign-thread usage. Descendant and approval-reviewer coverage remains unknown; no complete delegated-task price is claimed.
- Task-level switch feedback does not establish a reason for every configuration transition. Segments are not a complete retry graph.
- A completed or interrupted Codex turn says nothing by itself about user acceptance. Feedback time is not automatically acceptance time. No answer remains unknown.

## Private state and export

The helper creates its private directory with restrictive permissions and writes summary/export files with owner-only permissions. SQLite journals intended output before publication. A failed write leaves a pending record; recovery publishes that same record before subsequent work can be consumed. Files are published with an atomic rename. The database includes raw local source mappings and must never be exported.

`preview-share` rebuilds a fresh recursive allowlist and computes its checksum. `export` verifies that checksum plus explicit confirmation, writes the exact payload and records the export locally. It never sends it anywhere. A revised summary requires a new preview. The share payload excludes tool names, identities, raw source IDs, paths, conversation/reasoning text, arguments/results and instruction bodies. Free-form source labels are restricted; unsupported labels become unknown.

## Permissions and unsupported information

Reading a local log, writing output, installing a skill and accessing a network destination are separate capabilities. None is granted by `SKILL.md`. Use an already permitted output location. A restricted host may prevent log reads or Python execution. A remote/cloud environment may have no access to desktop history. Explain the specific failure and offer a manual/preview result without fabricated counts.

The code does not obtain a complete historical enabled-tool/plugin/skill manifest, provider attestation, hidden retries, human active/repair time, actual billing, artifact adoption, test outcomes or future defects. Current context can be compacted; it is not an exact transcript or token ledger. Semantic suggestions are optional and must not be labelled device-only when made by a hosted model.

Only local Codex rollout formats exercised by the tests are supported. Other harnesses, receiver authentication, uploaded-submission deduplication and pooled analytics need separate work. Local file checksums are integrity aids, not anti-fraud evidence or proof of served model identity.
