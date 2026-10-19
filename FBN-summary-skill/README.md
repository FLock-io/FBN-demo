# Use the FBN task-summary skill

## Glossary

- FBN: FLock Benchmark Network.
- Codex: the agent environment supplying local session records.
- CodexBar: the earlier demo's account-usage monitor, not a runtime dependency here.
- Skill: instructions and supporting tools loaded into the active agent conversation.
- Task fingerprint: the reported setup and measured usage for one user objective, plus optional reviewed feedback.
- Turn: one cycle of agent work; a task can contain several turns.
- Control turn: the skill invocation, review, feedback or export dialogue; excluded from task measurement.
- JSON / JSONL: structured text data / one structured record per line.
- CLI: command-line interface; the bundled Python helper.
- SHA-256: a checksum used to confirm the exact export payload, not proof of model identity.
- Checkpoint: private local state retaining selected work and control turns across runs.
- Python: the programming language used by the helper; version 3.9 or newer is sufficient.

This folder is the complete skill. It needs Python's standard library only. It reads Codex rollout metadata, writes one local task summary, and optionally exports a redacted JSON file. It does not start another model session, contact a service, run CodexBar or require the dashboard.

## Use in this chat

Tell Codex:

> Use the skill at `/Users/yifanxie/playground/flock/FLock-Benchmark-Network/FBN-demo/FBN-summary-skill/SKILL.md` to summarise the task I just finished. Save locally; I can skip satisfaction feedback.

This uses the saved skill directly without changing user-level configuration. If you later install this folder in a skill-discovery location supported by your host, invoke it as `$fbn-task-summary`. Its metadata requests explicit invocation only. No custom `/fbn-task-summary` slash command or global installation is assumed.

The skill shows the proposed task range and asks for confirmation plus optional feedback in one exchange. Outcome, correction count, experience 1–10, reuse and a switch reason may all remain unknown. It then returns a task pulse and the saved file. Optional export has a separate exact-payload preview.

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

Copy the returned `summary_id` into `FBN_TASK_ID`. The example includes two work turns, a configuration change, an interrupted first turn, duplicate and late usage, and a summary turn. Expected work total: **170 tokens**, **2 work turns**, **1 logged follow-up**, **3 observed tool calls**, **10 elapsed minutes**. The summary turn's 200 tokens are excluded.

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
/Users/yifanxie/playground/flock/FLock-Benchmark-Network/FBN-demo/data/local/task-summaries
```

The helper uses `CODEX_THREAD_ID` when the host exposes it and respects `CODEX_HOME`. These variables are observed capabilities, not guaranteed on every surface. Inspect first:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" inspect
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" prepare --invocation-turn current --output-dir "$FBN_TASK_OUT"
```

The default start follows the last consumed task/control span. On a first run, the entire preceding chat is only a provisional range, requiring review. Use `--from-turn t4 --boundary-source task_start_message` to propose a narrower start. If identity cannot be resolved, use `discover --limit 10` and explicitly select `--session-file` or `--session-id`. A working-directory match never selects a source automatically.

For offline work, explicitly provide `--from-turn` and `--through-turn`; do not include the skill's own work. Later `save`, `amend`, `preview-share` and `export` commands default to marking the active turn as skill control. Supply `--control-turn none` only when operating offline, outside the source conversation. Never use it to count skill dialogue as new task work.

When saving after a review response, the current response turn is recorded as control. Additional feedback uses `amend`; a later “no export” reply uses `mark-control`:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py" mark-control --summary-id "$FBN_TASK_ID" --output-dir "$FBN_TASK_OUT"
```

Repeated invocation without new work returns the same summary. A draft's end remains fixed even after more dialogue; adjust its start with `prepare --draft-id … --from-turn tN`. `discard --draft-id …` abandons only an unsaved draft. `recover --output-dir …` finishes an interrupted file publication without losing its selected range. Saved summaries can be amended, not silently overwritten as new tasks.

The original project also exposes the same helper as `python3 -m collector task-summary …`; it defaults to the project's ignored output directory and does not start collection/server processes.

## Optional context suggestions and missing telemetry

Metadata/manual mode is the default. If the user enables suggestions from the active agent's existing context, provide a separate file such as:

```json
{"category":{"label":"coding","confidence":0.9},"followups":{"f1":{"label":"clarification","confidence":0.6}}}
```

Pass it to `save` or `amend` with `--suggestions PATH --allow-context-suggestions`. Suggested and reviewed labels remain separate. This does not run a classifier or authorize sending raw logs to another model; a hosted active agent is not an on-device classifier.

If source logs are unavailable, `manual --output-dir …` creates a clearly labelled draft with unknown configuration/resources. Save it with explicit boundary confirmation and optional user feedback; never present it as measured telemetry. If Python or file writes are blocked, the agent can provide a labelled preview in chat and explain the specific missing capability.

See [record and limits](references/record-and-limits.md) for the schema, privacy, approval boundaries and interpretation rules. Receiving uploads, cross-task analytics and other harness adapters remain future work.

## Maintain and verify

Runtime files in `scripts/fbn_capture/` are generated from the maintained `FBN-demo/collector/` modules. To change them, edit the canonical module and run:

```bash
python3 FBN-summary-skill/scripts/build_bundle.py
python3 FBN-summary-skill/scripts/build_bundle.py --check
python3 -m unittest discover -s FBN-summary-skill/tests -v
```

Run those commands from the `FBN-demo` repository. To make a distributable archive, add `--zip FBN-summary-skill/dist/fbn-task-summary.zip` to the build command. The archive contains no local summaries or database. A copied/extracted skill's runtime works without this checkout; the maintainer rebuild command intentionally requires it.

## Verification on 19 October 2026

The skill passed 28 behavioral tests, including consecutive tasks, repeated invocation, late/duplicate/conflicting usage, partial records, unknown feedback, optional suggestions, recoverable publication and recursive export privacy. The existing companion's 26 tests passed, including its five loopback HTTP checks. Skill metadata validation also passed.

An extracted archive completed prepare → reviewed save → exact preview → export from an unrelated directory under Python 3.9.6. Its fictional task retained 170 work tokens and excluded 200 summary tokens. A draft of one completed local task independently matched 17 native request records; real satisfaction feedback and boundary confirmation were left unknown. No personal source identifiers or records are included in this folder or archive.

The updated demo workflow and expanded skill capability card were checked in the browser with no console errors or horizontal overflow. The temporary verification server was stopped. User-level skill discovery was not changed; direct-path use above is available, while selector installation remains a separate host action.
