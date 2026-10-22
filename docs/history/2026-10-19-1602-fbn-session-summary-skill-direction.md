# FBN direction note: an end-of-task summary skill

Archived evidence: paths and version claims describe the earlier layout. See the [current README](../../README.md) and [architecture](../architecture.md).

Written 19 October 2026, 16:02 Asia/Shanghai (UTC+8). Findings were checked against the repository at commit `dda0266` and the hosted page `https://fbn-demo.vercel.app/workflow.html?source=demo&mode=synthetic&start=2026-10-13&end=2026-10-19` on the same day.

Revision: revised 2026-10-19 16:09 Asia/Shanghai, following the scope correction. The skill covers one just-finished task per run. Collection and interpretation infrastructure is now future work.

## Glossary

- FBN: FLock Benchmark Network.
- Skill: a packaged instruction file (for example `SKILL.md`) that an agent harness such as Codex, Claude Code or Cursor loads when the user invokes it.
- Harness: the app, instructions, tools and execution environment around a model (same meaning as `docs/SOURCE_NOTES.md`).
- Task: one piece of work the user did with AI, from the user's task-start message to the point they consider it finished. A session can contain several tasks.
- Configuration fingerprint: the recorded model, reasoning effort, host and other known setup details for an attempt (`AGENTS.md`, `PLAN.md`).
- Usage footprint: the interactions, time, tokens and outcomes associated with that setup (`AGENTS.md`, `PLAN.md`). Some pages call this the "usage fingerprint" (`app/observatory/assets/app.js`).
- Task footprint: the term used in the 19 October review (also "task fingerprint" or "digital footprint"). In this note it means configuration fingerprint + usage footprint for one task.
- Lens: in the repository, "Interaction Lens" is the view that classifies each user follow-up by intent. See open question 2 for the wider meaning raised in the review.
- Enrichment: user-supplied context added after the work (category, difficulty, outcome, corrections, reuse, experience score, switch reason).
- Task summary: the allowlisted JSON record the skill produces for one task.

## Background

A product review of the FBN demo conceptual pages established the direction below.

The demo today has three steps (`app/workflow.html`): 01 Capture (CodexBar + Codex session records), 02 Usage enrichment (review a finished task), 03 FBN dashboard (model-quality views). Capture works by reading local Codex logs in the background. Enrichment happens later, in a separate browser workspace. The hosted demo is fictional only; actual capture runs only locally (`README.md`, "Hosted deployment").

## New direction

Next work focuses on an agent skill that the user invokes right after finishing using AI for a task, whether coding or any other model use. The skill should:

1. capture the key task fingerprint, as used in the demonstrator pages;
2. capture the nature or type of the task and the "lens" of the task;
3. optionally let the user give satisfaction feedback on the result;
4. then offer the user the option to upload the resulting task summary to FBN.

This moves the "brief outcome check at a natural stopping point" from the Plugin Companion concept (`app/observatory/assets/app.js`, `companion()`) into the harness itself. It also fits the packaging idea already noted in `PLAN.md` slice 5: "A possible thin wrapper exposes local summary/feedback through MCP and provides a usage skill. It must not launch another inference session to observe existing sessions."

## Scope

In scope:

- One run of the skill = one task = one task summary.
- The summary holds the footprint of that one just-finished task only. It is not a whole session, not several tasks, and not an aggregate across tasks.
- The skill writes the summary to a local file. It may offer an optional, opt-in upload or export step, which hands the file to a destination the user chooses.

Out of scope for now (future work):

- Infrastructure to gather task summaries: the receiving FBN service, its API, authentication, consent records, participant keys and deduplication.
- Infrastructure to interpret summaries: aggregation, cross-task and cross-user metrics, and dashboard analytics. The dashboard metrics in finding (c) describe how summaries could be interpreted later. The skill does not compute them.

## Current implementation findings

### (a) Fingerprint and footprint fields that exist today

All automatic capture comes from Codex JSONL session logs (`~/.codex/sessions`, `~/.codex/archived_sessions`) and the CodexBar CLI. Parser version `fbn-local-3` (`collector/sources.py`, `VERSION`). There is no adapter for Claude Code, Cursor or any other harness.

Session level (`collector/sources.py`, `parse_record`, `session_meta` record):

| Field | Source field | Notes |
|---|---|---|
| `id` | `payload.id` / `session_id` | Stored as a salted SHA-256 hash (`opaque()`); the salt is local to each install. |
| `project` | `payload.cwd` | Only the folder basename is kept. |
| `runtime` | `payload.cli_version` | Harness version. |
| `provider` | `payload.model_provider` | Reported label. |
| `host` | `payload.originator` | App origin (desktop, CLI and so on). |
| `issues` | derived | `legacy_counter_reset`, `foreign_usage_excluded`, `conflicting_native_usage`, `unidentified_native_usage`, `malformed_line`. |

Turn level (`ensure_turn`, `turn_context`, `event_msg`):

| Field | Notes |
|---|---|
| `model`, `effort` | Per turn, from `turn_context`. Changes inside a session are preserved. `configuration` = `"{model} · {effort}"` (`collector/engine.py`, `dataset`). |
| `permission.sandbox`, `permission.approval_policy`, `permission.reviewer` | From `turn_context`. |
| `started_at`, `ended_at`, `status` | `active`, `completed` or `interrupted` (from `task_complete` / `turn_aborted`). |
| `first_token_ms` | Only when recorded. |
| `tools` | Map of top-level tool-call name → count. No arguments. |
| `messages` | Count of user messages in the turn. |
| `resources` | `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens`, `total_tokens` (`TOKEN_KEYS`). Native request records are preferred and deduplicated; legacy counters are differenced. `resource_source` and `coverage_note` record which was used. |

Event level: `id`, `turn_id`, `timestamp`, `type` and `tool`. Types are `user_message`, `user_followup`, `tool_call`, `assistant_final`, `task_started`, `task_complete`, `turn_aborted` and `thread_settings_applied`. Each event also carries `intent`, which comes from a user label and defaults to `unknown`.

Task level (`collector/engine.py`, `dataset`). This is the most relevant existing structure for a one-task summary. Each session starts as one provisional task. The user can split it at a turn (`boundaries` table, `split()`), so one task is a run of consecutive turns that starts at a boundary turn. The user can also link segments across chats (`links` table). A task carries `members` (with `turn_ids` and `boundary`: `provisional` or `reviewed`), `configurations`, `resources` (summed over its own turns), `reviewed_corrections`, `unreviewed_followups`, `linked` and `feedback`. `collector/observatory.py` adds per-task `elapsed_minutes`, `timestamp`, `config` (or "Mixed configurations") and an event list. Sessions whose only known model is `codex-auto-review` are marked `automated_review`.

Cost: CodexBar provides only aggregate cost (`totals.totalCost`, daily/model breakdowns, `coverage`, `reportingPeriod`; see `sanitize_bar`). Session and task cost are explicitly `None` (`cost_note`, `task_cost_note`). Account quota windows (`usedPercent`, `windowMinutes`, `resetsAt`) are account-scope only. Neither belongs in a one-task summary.

Not captured (listed as gaps or "Build required" in `app/plugin.js`, `signals`): regenerations and retries (`attempts`, `host`), artifact adoption and test/check results, human active/idle/repair time (`active-time`), acceptance time (`acceptance`), later defects (`durability`), a complete enabled tool/plugin/skill/instruction manifest (`manifest`), attributable task cost (`pricing`), and served-model attestation. Conversation text and tool arguments are deliberately never stored (`collector/sources.py` docstring; `README.md`, "Use" step 6).

### (b) Task information, categories and lenses modelled

User enrichment, stored per task (`collector/engine.py`, constants and `save_feedback`; form in `app/app.js`, `renderDetail`):

| Field | Allowed values |
|---|---|
| `category` | `unknown`, `coding`, `research`, `writing`, `data`, `operations`, `other` |
| `difficulty` | `unknown`, `routine`, `complex` |
| `outcome` | `unknown`, `accepted`, `partly_done`, `unsuccessful` |
| `corrections` | blank or whole number 0–10000 |
| `reuse` | `unknown`, `yes`, `maybe`, `no` |
| `experience_score` | blank or whole number 1–10 |
| `switch_reason` | `unknown`, `failure`, `quota`, `price`, `experiment`, `other` |
| `excluded` | true / false |
| `reviewed_at`, `source` | set on save (`user_feedback`) |

Follow-up intent, the "Interaction Lens" (`INTENTS`): `unknown`, `correction`, `clarification`, `new_requirement`, `exploration`. In the conceptual pages these appear as Correction / Clarification / Scope expansion / Exploration / Uncertain (`app/observatory/assets/app.js`, `drawLens`, `companion`).

The six dashboard views act as the analysis lenses (`app/plugin.js`, `views`): Task Atlas, Interaction Lens, Value Frontier, Comparison Lab, Enrichment Companion and Community Experience.

Inconsistency to note: the conceptual preview uses different category names (`Code repair`, `Research synthesis`, `Document design` in `app/observatory/assets/app.js`, `cats`) and outcome labels (`Done`, `Partly done`). The saved-data pipeline uses the engine values above.

Task category labels are manual today. `app/plugin.js` (`classification`) proposes optional local suggestions with `suggested_label`, `confidence`, `label_source` and `reviewed_label`, and states that any content processing needs a separate, explicit local-only design.

### (c) What the dashboard shows (future interpretation only)

These are cross-task views. The skill does not compute them. They are recorded here because they show which per-task fields later interpretation would need.

- Engine metrics (`collector/engine.py`, `metrics`; `/api/summary`): `tasks`, `known_outcomes`, `accepted`, `low_repair_accepted`, `outcome_coverage`, `confirmed_share`, `unknown_outcomes`, `excluded`, `token_total`, `token_tasks_known`, `median_corrections`, `correction_count_coverage`, `reuse_counts`, `reuse_answered`, `reuse_yes_share`, `estimated_cost_per_accepted_task` (always `None`).
- Personal dashboard (`app/observatory/assets/personal.js`, `stats`, `groupMetrics`): accepted / all, confirmed low repair, would use again, median corrections, recorded and mean tokens, median elapsed minutes, mean experience score.
- Community Experience concept (`app/observatory/assets/community.js`): model × effort averages of a 1–10 score, rating distributions, reported-done share, median corrections and reuse share.

These views need the following from each task: `outcome`, `corrections`, `reuse`, `experience_score`, `category`, `difficulty`, the configuration, `total_tokens` and `elapsed_minutes`. The one-task summary below includes all of them.

Two single-task displays are directly relevant to the skill's output:

- Session detail (`app/app.js`, `renderDetail`): known tokens, cached input, output tokens, elapsed time (labelled "not active time"), and a configuration fingerprint card (reported setups, host / runtime, provider, permissions, tool inventory caveat, cost unavailable).
- Plugin Companion "Task pulse" (`app/observatory/assets/app.js`, `companion`, `drawFeedback`): configuration fingerprint, then usage fingerprint (turns, follow-ups, tokens; category, attempts, tool calls, elapsed), then follow-up intent, outcome, reuse, and a "Local summary preview" with an include-in-summary toggle. This is the closest existing design to the skill.

Export: `redacted_export` (`collector/engine.py`; `/api/export`) produces schema `fbn-summary-1`. Each per-task entry contains `id`, `configurations` (non-model strings replaced by "other reported configuration"), `resources`, selected `feedback` fields, `linked_segments`, `reviewed_corrections` and `unreviewed_followups`. One such entry, without the window-level `metrics` block, is the natural base for the skill's one-task record. It omits `switch_reason`, which `collector/observatory.py` adds back.

## Proposed skill specification

Working name: `fbn-task-summary`. This is a proposal, not an implementation.

### Trigger

- The user invokes the skill explicitly, right after finishing a task with AI (for example "/fbn-task-summary" or "summarise this task for FBN"). There are no passive hooks and no background observation (`PLAN.md`, slice 5).
- Each run summarises exactly one task: the one that has just finished. Running it again later in the same session summarises the next task.
- The skill runs inside the active harness and must not start a separate inference session to inspect the work.
- The skill's own turn and tokens are excluded from the task. The task ends at the last turn before the invocation.

### Inputs read locally

1. Harness session record for the current session. For Codex, the newest rollout JSONL in `~/.codex/sessions` whose `session_meta.cwd` matches the working directory, parsed with the existing `collector/sources.py` rules (metadata only). Claude Code and Cursor need new read-only adapters (gap).
2. A small local skill state file (proposed; for example `data/local/skill-runs.json` or a per-user equivalent). It records, for each session, the last turn already summarised, so the next run knows where the new task starts.
3. Optional: the agent's own view of the conversation, used only to suggest task boundaries, category, difficulty and follow-up intents. Suggestions carry `label_source: "agent_suggestion"` and must be confirmed or changed by the user. Conversation text never enters the summary.
4. Not read: CodexBar aggregate cost and quota (account scope, not attributable to one task).

### Task-boundary detection (open question)

The skill must identify which turns belong to the just-finished task. Candidate rules, in proposed order of preference:

1. Since the last skill run in this session: start at the first turn after the turn recorded in the skill state file. This works for consecutive tasks in one long session.
2. Since the user's task-start message: if the agent can see which user message started this task, propose that turn as the start. The agent knows this from its context. The parser does not keep text, so the turn id is the only thing stored.
3. Whole session: if there is no earlier run and no clear start, propose the first turn of the session.
4. User confirmation: always show the proposed range (for example "Turns 4–9, 15:12–15:47, 6 turns") and let the user move the start before the summary is written. This mirrors the existing split-at-a-turn control (`collector/engine.py`, `split()`).

Record which rule was used (`boundary_source`: `since_last_run`, `task_start_message`, `whole_session` or `user_adjusted`). A task that continued from another chat (the existing `links` feature) is not covered in this first version.

### One-task footprint schema (mapped to existing fields)

```json
{
  "schema": "fbn-task-summary-0",
  "created_at": "ISO 8601 with offset",
  "task": {
    "boundary_source": "since_last_run | task_start_message | whole_session | user_adjusted",
    "started_at": "<first turn started_at>",
    "ended_at": "<last turn ended_at>",
    "elapsed_minutes": 0,
    "final_status": "completed | interrupted | active | unknown"
  },
  "configuration": {
    "harness": {"name": "codex", "host": "<host>", "runtime": "<runtime>", "provider": "<provider>"},
    "configurations": ["<model> · <effort>"],
    "config": "<single configuration or 'Mixed configurations'>",
    "permission": [{"sandbox": "...", "approval_policy": "..."}]
  },
  "usage": {
    "turns": 0,
    "user_followups": 0,
    "tool_calls": 0,
    "tool_names": {"<name>": 0},
    "resources": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0, "total_tokens": 0},
    "resource_coverage": "n/m turns",
    "first_token_ms": null,
    "issues": [],
    "cost": null
  },
  "nature": {
    "category": {"suggested_label": null, "label_source": null, "reviewed_label": "unknown"},
    "difficulty": {"suggested_label": null, "label_source": null, "reviewed_label": "unknown"},
    "interaction_lens": {"correction": 0, "clarification": 0, "new_requirement": 0, "exploration": 0, "unknown": 0}
  },
  "feedback": {
    "outcome": "unknown",
    "corrections": null,
    "experience_score": null,
    "reuse": "unknown",
    "switch_reason": "unknown"
  },
  "not_available": ["task_cost", "active_time", "regenerations", "enabled_tool_bundle", "model_attestation"]
}
```

Field mapping:

- `task.*`: turn `started_at`, `ended_at` and `status` over the selected turns. `elapsed_minutes` is computed the same way as `collector/observatory.py`.
- `configuration.*`: session `host`, `runtime`, `provider`; per-turn `model`, `effort` and `permission`. `harness.name` is new; it is implied today because only Codex is supported.
- `usage.*`: counts of selected turns, `user_followup` and `tool_call` events, the turn `tools` maps and summed `resources` (the `add_usage` rule). `first_token_ms` is for the first turn, when recorded.
- `nature.*`: `CATEGORIES`, difficulty values and `INTENTS`. The label structure follows `app/plugin.js` (`classification`).
- `feedback.*`: same fields and value sets as `save_feedback`.

The summary contains no dashboard metrics (no shares, medians or totals across tasks). It also leaves out the project name, file paths, raw session ids and conversation text. `tool_names` should be omitted from any upload by default, because tool names can reveal private MCP servers.

### Task nature and lens

- `category`: reuse the engine list (`coding`, `research`, `writing`, `data`, `operations`, `other`, `unknown`).
- `difficulty`: `routine`, `complex`, `unknown`.
- `interaction_lens`: counts of this task's follow-ups by intent (`correction`, `clarification`, `new_requirement`, `exploration`, `unknown`).
- The wider "lens of the task" from the review is not yet defined in the repository; see open question 2.

### Optional satisfaction feedback

These use the same questions and value sets as `save_feedback`, asked about this one task. Each can be skipped, and skipped answers stay `unknown` or blank.

1. Did the task work out? `accepted` / `partly_done` / `unsuccessful` / skip.
2. How many of your follow-ups were corrections? A whole number, or skip.
3. Overall experience, 1–10 (1 Poor, 5 Mixed, 10 Excellent, as in `community.js`), or skip.
4. Would you use this setup again for similar work? `yes` / `maybe` / `no` / skip.
5. Only if the model or effort changed during the task: why? `failure` / `quota` / `price` / `experiment` / `other` / skip.

Keep outcome, experience and reuse as separate signals (`app/plugin.html`: "Keep 'would use again' and experience ratings as separate satisfaction signals"). A completed turn is not acceptance.

### Output

The skill shows a short "task pulse" for this one task in the chat, in the same order as the Plugin Companion card:

```
FBN task summary (local, not uploaded)
Task: turns 4–9 · 15:12–15:47 Asia/Shanghai · 35 min elapsed (not active time) · since last run
Configuration: gpt-… · high | Codex <host> <runtime> | provider: <label>
Usage: 6 turns · 2 follow-ups · 14 tool calls · 41,200 tokens (6/6 turns known)
Nature: coding · complex | follow-ups: 1 correction, 1 new requirement
Feedback: accepted · 1 correction · experience 8/10 · would reuse: yes
Not available: task cost, active time, regenerations, full tool/skill bundle
```

It then writes the JSON record above to a local file, one file per task (for example `fbn-task-<created_at>.json` under a local summaries folder).

### Optional upload or export

- After the summary is shown, ask once: "Share this task summary?" The default is no.
- Before confirmation, show the exact JSON that would leave the machine.
- Share only the task summary record. Never share conversation text, prompts, outputs, tool arguments, file paths, project names, account identities or raw session ids. The repository already applies this rule to its local export (`collector/sources.py`; `redacted_export`; `README.md`, "Use" step 8).
- The receiving FBN service is out of scope. For now, the step can only export the file or send it to a destination the user configures. Keep a local log of what was shared and when.

## Gaps and open questions

1. Task-boundary detection: which rule should be the default (since the last run, since the task-start message, or the whole session), and how much confirmation should the user give? What should happen when a task spans several chats, or when a session holds unfinished earlier work that was never summarised?
2. What does "lens" mean? The repository only defines the Interaction Lens (follow-up intent). Does the review mean that, or a new per-task axis such as goal type (build, fix, explain, explore) or evaluation perspective (correctness, speed, cost)?
3. "Task fingerprint" is not a repository term. Confirm it means configuration fingerprint + usage footprint for one task, kept as two parts as `AGENTS.md` requires.
4. Harness coverage: only Codex logs are parsed. Claude Code, Cursor and others need their own read-only adapters, and their record formats need checking.
5. Session identification: the parser keeps only the `cwd` basename. Reliably finding the current session file needs the raw session id or a match on recent activity, done inside the skill.
6. Agent-suggested labels and boundaries use conversation content, even though it stays local. `app/plugin.js` says this needs an explicit local-only design. Decide whether this is allowed by default.
7. Regenerations, retries, active time and per-task cost are not captured. The summary must show them as unavailable, not zero.
8. Value sets differ between the conceptual pages and the engine: category names, `Done` vs `accepted`, reuse `Not sure` vs `unknown`, corrections `4+` vs a whole number. Use the engine values for the skill.
9. Recent records: the newest turn may still be incomplete in the log when the skill runs (the parser waits for complete lines). The skill may need a short wait or re-read.
10. Timezone: the engine uses `Asia/Macau`. It has the same UTC+8 offset as Asia/Shanghai, but the skill should write explicit offsets.

## Future work (out of scope now)

- Collection: an FBN service to receive task summaries, with consent scope, participant keys, submission ids, deduplication and source-quality checks (`app/plugin.js`, `community`).
- Interpretation: aggregation and dashboard analytics over many summaries, such as the metrics in finding (c), the Task Atlas, Value Frontier, Comparison Lab and Community Experience views.
- Trust: reported model labels are not provider attestation, and shared summaries could be fabricated. This matters once summaries are pooled.
- Cross-chat tasks, per-task cost attribution, and regeneration and active-time capture.

## Next steps

1. Agree on the default task-boundary rule and the meaning of "lens".
2. Draft `SKILL.md` for Codex first. Back it with a small local CLI command that reuses `collector/sources.py` parsing and `save_feedback` validation (for example `python3 -m collector task-summary --since last-run`).
3. Add the `fbn-task-summary-0` record and its tests, including a test that no text, path or argument leaks, and a test that boundaries pick only the turns of the just-finished task.
4. Implement the local state file that records the last summarised turn per session.
5. Keep the share step as a local export of the exact JSON, until a receiving service is in scope.
6. Check the Claude Code and Cursor session record formats and decide which adapter comes second.
