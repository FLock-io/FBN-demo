# Source notes for the first FBN build

## Glossary

- Skill: reusable instructions and supporting tools loaded into the active agent conversation.
- Python: the programming language used by the collector and standalone helper.
- Checksum: a value identifying the exact file contents; not proof of the served model.

- FBN: FLock Benchmark Network.
- Codex: the agent environment providing local session records.
- CodexBar: the open-source usage monitor providing account and aggregate resource snapshots.
- CLI: a command-line executable used from a terminal or script.
- JSON / JSONL: structured text data / one structured record per line.
- MIT: the license used by CodexBar, permitting reuse with its notice.
- RDS: Robot Dispatching System, the earlier warehouse replay prototype.
- Kaggriculture: the earlier Kaggle experiment project.
- Schema: the field names and structure of a data record.
- Parser: code that reads source files into normalized records; `fbn-local-3` is its current version label.
- Native request record: a source token-usage entry with an associated request identity.
- Harness: the app, instructions, tools and execution environment around a model.
- Attempt: one effort with a configuration toward a task, which may need retries or delegated work.
- Manifest: a versioned snapshot describing a configuration's known components.
- Acceptance: the user's confirmation of an acceptable result, distinct from a completed system turn.

Checked on 14 October 2026. The planning reconnaissance below is retained as source history. The implemented adapters and real-data checks are documented in `VERIFICATION.md`.

## Implemented capture

Installed version remains `0.73.0`. The supported cost JSON provides rolling-period, daily, model, and project totals; no individual session rows appeared despite the grouping flag. The local adapter therefore uses CodexBar for aggregate cost/quota and direct logs for missing session/interaction detail. The collector selects native request usage over duplicate legacy counters, retains independent source timestamps, and never adds both readings.

Actual payloads were exercised through the running local server. Cost and account quota were healthy at the final check. Quota was initially unavailable in the sandboxed probe; the application correctly retained the unavailable state until a successful capture. Two bounded completed-session totals and a captured aggregate reconciled. Identity-bearing initial probes and numeric verification artifacts remain in ignored local folders.

Parser version `fbn-local-3` records only allowlisted metadata: model/effort, host/runtime, permission type/policy, event/tool names, timing, and token categories. Source text, arguments, credential/configuration bodies, and private roots are excluded from normalized records. No CodexBar source code was copied.

## Local visual reference

`/Users/yifanxie/playground/flock/FLock-Benchmark-Network/conceptual-design/` currently contains Task Atlas, Interaction Lens, Value Frontier, Comparison Lab, Plugin Companion, and Community Experience, with shared browser assets.

Read `design-notes.md` and `evidence/codex-field-inventory.json`. The first five designs use fictional deterministic usage; the community page uses fictional ratings and page-memory feedback. Their existing checks establish mockup behavior only. Preserve those pages; adapt a copy into FBN-demo.

## Locally checked CodexBar

Executable: `/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI`.

Commands executed in this planning task: `--version`, `--help`, `cost --help`. Version returned `0.73.0`. The helper is installed but `command -v codexbar` returned no PATH entry.

Cost help confirms `--format json`, `--days`, `--group-by project|session`, `--refresh`, and experimental `--provider-native-only`. No usage/cost payload was collected for this planning deliverable. First implementation must inspect actual keys, coverage, and source periods; flags in help do not establish numeric correctness.

Candidate bounded probes, to run during implementation and keep private output in ignored `data/local/`:

```text
/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI usage --provider codex --format json
/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI cost --provider codex --days 7 --group-by session --format json
```

Probe flag compatibility before adding optional modes. Do not copy account identity, error text containing identities, or raw records into checked-in evidence.

## Upstream sources

- [CodexBar repository](https://github.com/steipete/CodexBar): primary project source.
- [CLI documentation](https://github.com/steipete/CodexBar/blob/main/docs/cli.md): JSON output, usage/cost distinction, session/project grouping, local server options. Upstream `main` can differ from installed `0.73.0`.
- [Provider documentation](https://github.com/steipete/CodexBar/blob/main/docs/providers.md): Codex local history reader and account-usage sources.
- [MIT license](https://github.com/steipete/CodexBar/blob/main/LICENSE): checked license; preserve copyright and license notice for substantial copied code. No CodexBar code has been copied here.
- [Official Codex app-server documentation](https://learn.chatgpt.com/docs/app-server): future client integration reference; not evidence that a new process can passively subscribe to every existing desktop conversation.

Use installed behavior for compatibility decisions. If importing upstream source, record a commit revision at that time; the planning task did not pin or clone upstream.

## Local Codex schema sample

A key-only read of the current 14 October session found `session_meta`, `turn_context`, `event_msg/task_started`, `event_msg/item_completed`, and `event_msg/token_count`. Fields include runtime/provider metadata, reported model/effort, turn identifiers, item start/end timing, and token info. No message bodies, tool arguments, credentials, or account values were exported.

The earlier concept inventory additionally documents completion/abort, settings-change, and native token-usage shapes in two October 10/13 samples. Handle these as versioned local file formats, not stable public contracts. The current active session cannot establish final completion, acceptance, or complete history coverage.

## Process references and adaptations

- `/Users/yifanxie/playground/flock/business_development/RDS/notes/Agents.md`, sections 3, 5, and 6: build one complete flow, run focused checks, repair core failures, and collect human visual/workflow feedback. Do not add a review phase for every module.
- `/Users/yifanxie/playground/flock/business_development/RDS/notes/PROJECT_PLAN.md`: start with supplied inputs and a working local demonstration; wider integrations follow later.
- `/Users/yifanxie/playground/kaggle-kaggriculture/.worktrees/replay-to-rule-v2-20260825/AGENTS.md`, lightweight process and rapid experiment sections: smallest relevant check plus a compact question/command/result/decision record; heavy release paperwork is opt-in.

Apply those process ideas to this prototype. Their competition, robot, model-selection, and repository-specific rules do not become FBN requirements. The short checkpoint here is maintained at milestones for resumption, rather than rewritten on each edit.

## Plugin capability map checked on 15 October 2026

Read the live Codex chat `01a123bd-957d-7a83-bbca-02079e9a69a1`, titled “Identify AI usage quality indicators”. Its proposed headline is accepted outcomes without substantial corrective work, with reuse kept separate. Its suggested additional indicators include time to acceptance, failure-driven switching, later defects and cost per accepted task. These are design proposals, not implemented capture or validated public benchmarks.

Rechecked the installed helper version (`0.73.0`), its current cost JSON field inventory, `collector/sources.py`, task/feedback projection, and the actual local API. The cost output contains provider totals, daily/model history and project aggregates. Provider-level `sessionCostUSD` / `sessionTokens` summary keys are not a per-chat row ledger; no individual session-row array was returned. FBN retains totals and daily/model fields but not CodexBar project-cost rows. Importing those project breakdowns is adapter/display work; attributable task prices still need request-to-task joins and supported pricing evidence. Key-only proof: ignored `output/local/codexbar-capability-keys.json`.

All three actual source statuses were healthy at the capability check. The page reads `/api/status` on entry and labels later stale/unavailable connections. Its inventory describes supported capture, not complete coverage for each session or future source health.

Working enrichment fields are category, difficulty, outcome, correction count, reviewed follow-up intent, task-level switch reason, reuse and overall experience, plus split/link boundaries. Acceptance timestamps, repair minutes, later-defect tracking, category-specific quality answers and dedicated rating history are not present. Current personal feedback-time filters use the mutable review timestamp; it must not be repurposed as time to acceptance.

The remaining plugin proposals include complete versioned configuration manifests, attempt/retry/delegation links, app-specific artifact/edit/check events, active/waiting/idle timing, attributable pricing, optional reviewed local classification, and consented multi-user aggregation. None was enabled by adding this capability page. The original concept gallery and personal feedback were not modified.

## Task-summary skill checked on 19 October 2026

The standalone skill is in `FBN-summary-skill/`. Parser `fbn-local-4` now resolves explicit usage/completion turn IDs without changing the active-turn pointer. Shared feedback validation works without the companion database. The skill helper reads one explicitly identified source chat, freezes one work range, excludes invocation/review/export turns and produces a single-task JSON record. Optional suggestions retain their source separately from reviewed labels; they are not an on-device classifier.

This host exposed `CODEX_THREAD_ID` but not `CODEX_TURN_ID`. Its desktop rollout runtime reported `0.162.0-alpha.2`; the independently installed shell CLI reported `0.153.4`. The helper reads the task's runtime metadata instead of substituting the shell CLI version. These observations are installation-specific, not stable guarantees for every Codex host.

Twenty-eight skill checks and 26 existing companion checks passed. An extracted bundle completed the fictional task flow on Python 3.9.6. A real completed-task draft matched an independently deduplicated ledger of 17 native requests; acceptance and satisfaction were left unknown. Private verification metadata is under ignored `output/local/`. The changed workflow and skill capability card passed a focused browser check; its temporary server used fictional state and was stopped.

Export is a confirmed local file write of the previewed allowlist, with a checksum and local export record. No receiving service, actual upload, full manifest, human active time, attributable billing or served-model attestation was added.
