# Use the FBN task-summary skill

## Glossary

- Embedded image bytes: image contents encoded inside a summary, rather than a reference to an image file.
- Output alias: a field name pointing to an identical retained output; stored in `output_aliases`.

- FBN: FLock Benchmark Network.
- Codex: the agent environment supplying local session records.
- CodexBar: the earlier demo's account-usage monitor, not a runtime dependency here.
- Skill: instructions and supporting tools loaded into the active agent conversation.
- Task fingerprint: the reported setup and measured usage for one user objective, plus optional reviewed feedback.
- Session: one saved Codex conversation, potentially containing several tasks.
- Batch processing: processing multiple selected saved sessions in one command.
- Deeplink: a link such as `codex://threads/<thread-id>` that identifies a Codex conversation.
- Incremental processing: skipping unchanged sources and replacing a changed session's summary at the same identity and path.
- Turn: one cycle of agent work; a task can contain several turns.
- Control turn: the skill invocation, review, feedback or export dialogue; excluded from task measurement.
- JSON / JSONL: structured text data / one structured record per line.
- CSV: a text table with comma-separated columns; batch input normally has one `deeplink` column.
- CLI: command-line interface; the bundled Python helper.
- SHA-256: a checksum used to confirm the exact export payload, not proof of model identity.
- Checkpoint: private local state retaining selected work and control turns across runs.
- Python: the programming language used by the helper; version 3.9 or newer is sufficient.
- Message classification: simple rules separating task requests, follow-ups, injected host context and summary dialogue.
- Narrative: a readable account of the task objective, requirements, work and outputs, separate from user-confirmed feedback.

This folder is the complete skill. Version 0.2.0 captures detailed conversation by default: substantive user prompts, visible assistant updates/final replies, user reactions, attachment references, and recorded tool inputs/results. Simple local rules classify messages and suggest follow-up intent. The skill's own invocation, review and sharing dialogue is excluded by default. No extra capture flag or separate user enablement is required. It needs Python's standard library only and does not start another model session, contact a service, run CodexBar or require the dashboard.

Capture keeps image references rather than embedded image bytes. Identical command-output fields are stored once, with `output_aliases` identifying the retained field. Re-extraction does not create prior-version copies; original input summaries remain in place.

Detailed summaries are private local files and may contain confidential task content. Redacted export remains a separate allowlisted projection without conversation, narrative, attachment paths or tool arguments/results. Reasoning events and injected system/developer context are not captured as task conversation.

## Offline whole-session batch processing

Use `scripts/fbn_batch_summary.py` to process saved sessions without an active chat, the desktop app, CodexBar or a server. The preferred input is a **CSV or JSON file listing Codex thread deeplinks**. Python 3.9+ and its standard library are sufficient. Resolve the helper to its absolute path when running from another directory. An extracted skill archive has the same layout and command.

For personal sessions, create `threads.csv` with one link per row and an optional header:

```csv
deeplink
codex://threads/<first-thread-id>
codex://threads/<second-thread-id>
```

Or use `threads.json` containing an array of link strings:

```json
["codex://threads/<first-thread-id>", "codex://threads/<second-thread-id>"]
```

Replace the placeholder IDs with the IDs from your links. Run:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_batch_summary.py" \
  --input "/path/to/threads.csv" \
  --output-dir "/path/to/private/summaries"
```

The same command accepts `threads.json`. The input file may also be the first positional argument, for example `python3 scripts/fbn_batch_summary.py threads.json --output-dir …`. CSV supports UTF-8 byte-order marks, quoted fields, blank rows, and a named `deeplink`, `url` or `thread_link` column alongside optional metadata. Headerless CSV must have exactly one column; JSON must be an array of strings. Invalid entries fail individually without copying their arbitrary contents into the report. Malformed CSV/JSON syntax or the wrong top-level structure is a setup error.

Links resolve to matching `session_meta` identities in local `CODEX_HOME/sessions` and `CODEX_HOME/archived_sessions`, defaulting to `~/.codex`. Use `--codex-home /path/to/codex-data` for another local installation, or `--sessions-dir /path/to/saved/sessions` to search only that saved-session directory. Lookup reads source headers and extracts only the selected sessions. It never opens the links, calls the desktop app or downloads cloud conversations. A missing or unidentifiable local source returns `session_not_found`; there is no fallback to the active or newest chat. An optional trailing slash, query or fragment is ignored when identifying a thread. Repeated links are skipped as `duplicate_deeplink` without duplicate summaries or usage.

From this repository, try the packaged fictional CSV list (an equivalent `examples/threads.json` is included):

```bash
python3 skills/fbn-task-summary/scripts/fbn_batch_summary.py \
  --input skills/fbn-task-summary/examples/threads.csv \
  --sessions-dir skills/fbn-task-summary/examples/batch-sessions \
  --output-dir data/local/batch-summary-links-example
```

Directory mode remains available explicitly: `python3 skills/fbn-task-summary/scripts/fbn_batch_summary.py --sessions-dir /path/to/saved/sessions --output-dir /path/to/private/summaries`. Without a link list, this recursively processes all supported `.jsonl` session files under the selected directory.

The source and output directories must be separate, with neither containing the other. Output must also be outside Codex's own data directory. Source files stay unchanged. Directory links and linked source files are skipped, so discovery cannot follow them outside the selected directory.

Each session produces `session-<summary_id>.json` with schema `fbn-session-summary-1`. Its explicit scope is **one session that may contain multiple tasks**; there is no inferred task count or task segmentation. The record contains the full eligible history in the available file, including earlier work before summary invocations. Rich conversation, user goals, visible updates/finals, response links, intent suggestions, attachment references, tool details, configurations, tokens, timing and coverage are included by default. Recognized historical invocation, boundary-review, feedback and sharing turns are excluded with the existing rules; developing the skill remains legitimate work.

The account in `nature.description` assembles recorded requests and final outputs. It is a local extract, not a generative narrative or an independent AI assessment. No model API is called. Requests after the first can concern different tasks, so subsequent-instruction counts do not establish task corrections. There are no questions: selecting whole-session processing establishes the boundary. Acceptance, satisfaction, outcome, correction count, experience and reuse stay unknown; this batch version has no feedback-input option.

Standard output is a private local JSON run report with per-source results and `created`, `updated`, `unchanged`, `restored`, `skipped` and `failed` counts. Link-list results include the canonical `deeplink` and `input_index` (the 1-based list entry); invalid entries retain only their index/reason. It contains local paths and thread identities; keep redirected reports private too. Exit status is **0** when there are no failures (skips are still listed), **1** for per-source failures after processing the other sessions, and **2** for invalid command/setup or an inaccessible checkpoint. An empty list or selected directory returns zero counts. Nothing is uploaded.

- Unchanged content and processing versions skip extraction and preserve the summary file and revision. Changed sources rebuild their full eligible history, replacing the existing file and increasing its revision once. Tokens are recomputed with the existing request deduplication; they are never added to the previous summary's totals.
- `.fbn-batch-state.sqlite3` journals batch publications separately from `.fbn-state.sqlite3`. Batch processing never reads or changes the single-task workflow's frozen boundaries, control checkpoints or consumed-work state, even when both outputs share a directory. Keep the batch checkpoint with its summaries; it retains raw local mappings and must stay private.
- A failed file write remains pending and is retried on the next run using the same record/revision. Link-list runs recover only selected sessions' pending publications. Missing or modified output files are restored from the checkpoint without recounting usage. Summaries and checkpoint files use owner-only permissions; the output directory uses mode `0700`. JSON publication uses a temporary file and atomic rename.
- Active sessions, partial trailing lines, missing lifecycle/turn identities and incomplete terminal history are skipped. Interrupted turns with recorded terminal markers are eligible and keep their interrupted status. Existing summaries remain at their last saved revision while newer work is deferred. A terminal marker establishes execution state, not successful task completion or user acceptance.
- Malformed/unreadable sources fail individually. Identical copies of one session are counted once; different contents with the same session identity fail as conflicting copies. Choose an unambiguous source directory to resolve that conflict. A source detected changing during extraction is deferred until the next run.

For Python callers, use `from fbn.summaries.batch import process_batch` in the repository or `from fbn.summaries.batch import process_batch` with the extracted skill's `scripts` directory on the import path. Call `process_batch(input_file="threads.json", output_dir="/path/to/private/summaries", codex_home="/path/to/codex-data")`, omitting `codex_home` for the default. The existing `process_batch(sessions_dir, output_dir)` directory call still works; optionally supply `input_file` to restrict it to listed threads. The repository module entry point is `python3 -m fbn.summaries.batch --input threads.csv --output-dir …`.

Batch execution saves detailed private records only. The separate `session_share_projection(record)` function returns a redacted allowlist in memory, preserving session scope and omitting conversation, account extracts, paths, tool details and raw source identities. It performs no file write or upload. The existing single-task `preview-share`/`export` commands continue to handle task summaries and reject session records. See [record and limits](references/record-and-limits.md) for evidence limits.

## Use in this chat

Tell Codex:

> Use the skill at `skills/fbn-task-summary/SKILL.md` to summarise the task I just finished. Save locally; I can skip satisfaction feedback.

Use the path relative to the repository root; from another working directory, substitute the location of your own clone. This uses the saved skill directly without changing user-level configuration. If you later install this folder in a skill-discovery location supported by your host, invoke it as `$fbn-task-summary`. Its metadata requests explicit invocation only. No custom `/fbn-task-summary` slash command or global installation is assumed.

The skill prepares detailed records, shows the proposed task range and offers optional feedback in one exchange. It uses the captured work to write a task narrative by default. Outcome, correction count, experience 1–10, reuse and a switch reason may all remain unknown. It then returns a task pulse and the saved file. Optional export has a separate exact-payload preview.

## Try the complete flow with fictional records

From this folder, set two task-specific shell variables:

```bash
FBN_SKILL_DIR="$PWD"
FBN_TASK_OUT="/private/tmp/fbn-task-summary-example"
```

Inspect and prepare the bundled example:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" inspect --session-file "$FBN_SKILL_DIR/examples/fictional-session.jsonl"
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" prepare --session-file "$FBN_SKILL_DIR/examples/fictional-session.jsonl" --from-turn t1 --invocation-turn t3 --output-dir "$FBN_TASK_OUT"
```

Copy the returned `summary_id` into `FBN_TASK_ID`. The example includes two work turns, a configuration change, an interrupted first turn, duplicate and late usage, and a summary turn. Expected work total: **170 tokens**, **2 work turns**, **1 classified follow-up**, **3 observed tool calls**, **10 elapsed minutes**. The summary turn's 200 tokens and its conversation detail are excluded.

After reviewing those boundaries, save the fictional feedback:

```bash
FBN_TASK_ID="paste-the-returned-summary-id"
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" save --draft-id "$FBN_TASK_ID" --confirm-boundary --feedback "$FBN_SKILL_DIR/examples/feedback.json" --intents "$FBN_SKILL_DIR/examples/intents.json" --control-turn t3 --output-dir "$FBN_TASK_OUT"
```

The result gives the pulse and absolute local file path. Feedback examples are fictional; do not apply them to real tasks. To skip feedback, omit `--feedback` and `--intents`. Unknown answers stay unknown.

Preview an optional share file:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" preview-share --summary-id "$FBN_TASK_ID" --control-turn t3 --output-dir "$FBN_TASK_OUT"
```

After reviewing the exact `payload`, set `FBN_TASK_SHA` to its returned `sha256` and export:

```bash
FBN_TASK_SHA="paste-the-preview-checksum"
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" export --summary-id "$FBN_TASK_ID" --expected-sha256 "$FBN_TASK_SHA" --confirm-export --control-turn t3 --output-dir "$FBN_TASK_OUT"
```

The exported file is under `exports/`; `uploaded` is always false. A changed revision invalidates the old checksum. The share file omits tool names as well as all paths, source IDs, content and arguments.

## Capture the current Codex task

Use the absolute helper path from any working directory. Choose a private output directory; the original checkout already ignores:

```text
data/local/task-summaries
```

The helper uses `CODEX_THREAD_ID` when the host exposes it and respects `CODEX_HOME`. These variables are observed capabilities, not guaranteed on every surface. Inspect first:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" inspect
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" prepare --invocation-turn current --output-dir "$FBN_TASK_OUT"
```

The default start follows the last consumed task/control span. On a first run, the entire preceding chat is only a provisional range, requiring review. Use `--from-turn t4 --boundary-source task_start_message` to propose a narrower start. If identity cannot be resolved, use `discover --limit 10` and explicitly select `--session-file` or `--session-id`. A working-directory match never selects a source automatically.

For offline work, explicitly provide `--from-turn` and `--through-turn`. Recognized summary invocations and their review replies are filtered automatically, even when included in that range. Rules recognize direct use/invoke/run/call requests and the named skill; mere discussion of developing it remains task work. Unrecognized control dialogue still needs an explicit boundary or the persisted `mark-control` checkpoint. Later `save`, `amend`, `preview-share` and `export` default to marking the active turn as skill control. Supply `--control-turn none` only when operating offline, outside the source conversation.

When saving after a review response, the current response turn is recorded as control. Additional feedback uses `amend`; a later “no export” reply uses `mark-control`:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" mark-control --summary-id "$FBN_TASK_ID" --output-dir "$FBN_TASK_OUT"
```

Repeated invocation without new work returns the same summary. A draft's end remains fixed even after more dialogue; adjust its start with `prepare --draft-id … --from-turn tN`. `discard --draft-id …` abandons only an unsaved draft. `recover --output-dir …` finishes an interrupted file publication without losing its selected range. Saved summaries can be amended, not silently overwritten as new tasks.

The repository exposes the same helper as `python3 -m fbn task-summary …` (the earlier `python3 -m collector task-summary …` still forwards); it defaults to the project's ignored output directory and does not start collection/server processes.

## Detailed capture, task narrative and suggestions

Detailed capture and rule-based classification are the defaults. `conversation.messages` keeps the selected prompts/replies with source origin, role, intent suggestion and response links. `conversation.tool_events` keeps recorded typed operations, or raw tool records when typed operations are absent in a turn. Its operation count has a different scope from the top-level tool-call counter. Media is retained as references; the helper does not read attachment contents or reconstruct source-truncated output.

`nature.description` initially contains the recorded objective, follow-up requirements and final outputs. The active agent should normally replace that extract with a concise evidence-based account by passing a local `--narrative PATH` file to `save` or `amend`, for example:

```json
{"objective":"Produce a weekly report","requirements":["Use complete reporting days"],"work_summary":"Produced the report and revised the date filter","outputs":["weekly-report.csv"],"unresolved":["User acceptance has not been provided"]}
```

That narrative is labelled `agent_summary`; it does not change user feedback or enter redacted sharing. Use only captured task work, not this skill's invocation, questions or export activity. The helper automatically excludes those control turns; developing or testing this skill can itself be legitimate task work.

Rule-based follow-up suggestions populate `suggested_label` and `suggested_interaction_lens`. Reviewed labels/counts stay separate and unknown until supplied. Additional active-agent suggestions can be provided without another user enablement, using a file such as:

```json
{"category":{"label":"coding","confidence":0.9},"followups":{"f1":{"label":"clarification","confidence":0.6}}}
```

Pass it to `save` or `amend` with `--suggestions PATH --allow-context-suggestions`. This flag distinguishes supplied model suggestions from the automatic rules; it is not an additional permission request. Suggested and reviewed labels remain separate. This does not launch another model or authorize sending raw logs to one; a hosted active agent is not an on-device classifier.

If source logs are unavailable, `manual --output-dir …` creates a clearly labelled draft with unknown configuration/resources. Save it with explicit boundary confirmation and optional user feedback; never present it as measured telemetry. If Python or file writes are blocked, the agent can provide a labelled preview in chat and explain the specific missing capability.

See [record and limits](references/record-and-limits.md) for the schema, privacy, approval boundaries and interpretation rules. Receiving uploads, cross-task analytics and other harness adapters remain future work.

## Maintain and verify

Runtime files in `scripts/fbn/` are generated from the maintained `FBN-demo/fbn/` modules. To change them, edit the canonical module and run:

```bash
python3 scripts/build_skill.py
python3 scripts/build_skill.py --check
python3 scripts/check.py
```

Run those commands from the `FBN-demo` repository. The build command also creates `dist/fbn-task-summary.zip`; use `--zip PATH` for another output. `--check` verifies runtime, manifest and the actual archive member list/content without writing. The archive contains no local summaries or database. A copied/extracted skill's runtime works without this checkout; the maintainer rebuild command intentionally requires it.

## Verification on 19 October 2026

The skill passed 28 behavioral tests, including consecutive tasks, repeated invocation, late/duplicate/conflicting usage, partial records, unknown feedback, optional suggestions, recoverable publication and recursive export privacy. The existing companion's 26 tests passed, including its five loopback HTTP checks. Skill metadata validation also passed.

An extracted archive completed prepare → reviewed save → exact preview → export from an unrelated directory under Python 3.9.6. Its fictional task retained 170 work tokens and excluded 200 summary tokens. A draft of one completed local task independently matched 17 native request records; real satisfaction feedback and boundary confirmation were left unknown. No personal source identifiers or records are included in this folder or archive.

The updated demo workflow and expanded skill capability card were checked in the browser with no console errors or horizontal overflow. The temporary verification server was stopped. User-level skill discovery was not changed; direct-path use above is available, while selector installation remains a separate host action.

## Verification on 22 October 2026

Version 0.2.0 passed 36 skill checks and 17 core parser checks. The new cases exercise default rich capture, host-context filtering, user-goal recovery, mirrored messages versus repeated human text, both final-reply phase spellings, automatic invocation/review exclusion, legitimate skill-development tasks, local tool/media detail, narrative amendments and redacted-export isolation.

The offline batch addition now passes 26 focused tests (62 skill checks total), including CSV/JSON link lists, saved/archived lookup, duplicate/invalid/missing links, selection-limited recovery, directory compatibility, full-history revisions, skill-control exclusion, interrupted/active/incomplete/malformed records, structured permission settings preserved as unknown, deduplicated usage, atomic-write recovery, private permissions, single-task state preservation and execution from an extracted archive in an unrelated directory. The shared parser's 17 core tests also passed. The rebuilt distribution was separately exercised from an extracted ZIP; current bundle synchronization and repository privacy checks passed.

An extracted ZIP completed prepare → save → exact preview → export from a separate working directory. A separately saved real-task example recovered three substantive user instructions, fourteen assistant messages and two follow-ups while retaining its original token totals. The original summary and source logs were checksum-verified unchanged. Real satisfaction feedback remains unknown. Private examples stay under ignored local storage and are not included in this bundle.

## Repository organization, 22 October 2026

Maintained implementation is in `fbn/capture/`, `fbn/feedback.py` and `fbn/summaries/`. This folder retains the standalone runtime and fictional examples; repository tests now live under `tests/capture/` and `tests/summaries/`. Generated `scripts/fbn_capture/` aliases retain earlier imports, while new Python integrations use `fbn.summaries`. Use the repository check command above before publishing; the extracted skill does not need the repository or its build tooling.
