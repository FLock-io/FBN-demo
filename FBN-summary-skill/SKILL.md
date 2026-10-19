---
name: fbn-task-summary
description: Capture the fingerprint of one just-finished task in the current Codex chat, review its boundaries, optionally record outcome and experience feedback, and save a local summary with optional redacted file export. Use when the user explicitly requests an FBN task summary.
---

# FBN task summary

## Glossary

- FBN: FLock Benchmark Network.
- Codex: the agent environment supplying this version's local session records.
- CodexBar: the earlier demo's usage monitor, not a dependency of this skill.
- Task fingerprint: configuration evidence and usage evidence for one user objective, kept separately.
- Harness: the app, tools, instructions and permissions around a model; this version supports local Codex records.
- Turn: one cycle of agent work, not necessarily a complete task.
- Control turn: this skill's invocation, boundary review, feedback or sharing dialogue; excluded from task usage.
- Interaction Lens: follow-up intent: correction, clarification, new requirement, exploration or unknown.
- JSON: structured text data; the summary's saved format.
- Helper: the bundled Python program that selects records, counts usage and saves files.

## Purpose and prerequisites

Summarise exactly one just-finished task. Use the active conversation and bundled helper; do not start another model session, the dashboard server, CodexBar, or a background watcher. Python 3.9+ is sufficient. The helper performs no network operations.

Resolve `scripts/fbn_summary.py` relative to this skill's actual directory. Choose a private writable output directory already ignored by source control or outside a repository. The original project uses `FBN-demo/data/local/task-summaries/`. Another installation must supply its own `--output-dir` or `FBN_SUMMARY_OUTPUT_DIR`; do not write runtime files into the installed skill folder.

For full command examples read [README.md](README.md). Read [references/record-and-limits.md](references/record-and-limits.md) when interpreting partial data or field provenance.

## Workflow

1. **Identify the exact chat.** Run `python3 scripts/fbn_summary.py inspect` using the helper's absolute path. It uses the current `CODEX_THREAD_ID` where available. For another explicitly selected source, pass `--session-file` or `--session-id`. If identity is missing or ambiguous, `discover` provides local file choices; ask the user to select one. Never silently choose the newest chat in the working directory. Inspection returns turn references and metadata, never message text.
2. **Freeze one task before this invocation.** Run `prepare --output-dir … --invocation-turn current`. Use `--from-turn tN --boundary-source task_start_message` when the task-start turn is clear from existing context. Otherwise retain the proposed provisional range. The helper resumes an open draft rather than replacing it. An explicit `--through-turn` is for offline capture; it must not include skill activity.
3. **Review once.** Show the proposed range, dates, configuration, recorded coverage and short pulse. In one compact question, confirm/adjust the boundary and offer optional category/difficulty, outcome, exact correction count, experience 1–10 and reuse. Ask switch reason only when a configuration changed. Every feedback question may be skipped; unknown is valid. If the user already specified an exact range, do not request the same confirmation again. Adjust a draft with `prepare --draft-id … --from-turn tN`; its original invocation cutoff stays fixed.
4. **Save the task.** Put only supplied answers in a private feedback JSON file and call `save --draft-id … --confirm-boundary --feedback … --output-dir …`. Omit `--feedback` if unanswered. Use an optional intents JSON mapping `f1`, `f2`, etc. to reviewed intents. The helper records the current review turn as control activity automatically. Do not label an inferred boundary or satisfaction answer as user-confirmed.
5. **Show the result and offer export.** Return the pulse and local file link. Explain partial/unavailable fields. Ask once whether to export a redacted file; default is no. Receiving uploads and community analytics are not part of this skill. If the user declines or continues this dialogue in another turn, call `mark-control --summary-id … --output-dir …` so that reply does not enter the next task.
6. **If export is requested, preview the exact payload first.** `preview-share --summary-id … --output-dir …` returns the JSON and its SHA-256 digest (a file-content checksum). Show that payload. After authorization of that payload, call `export --summary-id … --expected-sha256 … --confirm-export --output-dir …`. Return the exported file and state that nothing was uploaded. A changed summary needs a new preview. Do not invent an endpoint or send data merely because an export was requested.

Use `amend --summary-id …` for later feedback or refreshed late records; it preserves the task identity and frozen work turns. Use `mark-control` for additional skill-only dialogue. With no new work, `prepare` returns the existing summary, not a new task. A pending file write is recoverable through `recover`; do not delete the private state to bypass an error.

## Evidence and content boundaries

- The helper measures selected parent-chat records, not complete delegated work, human active time or billed cost. Token counts are model processing units. A partial known total is labelled a lower bound; missing values are null, not zero.
- A logged user-role record can be injected context. Treat its follow-up count as metadata with unverified human coverage. Follow-ups are not automatically corrections; completion is not acceptance. Keep correction count, reviewed intent, experience and reuse distinct.
- Keep configuration changes and interrupted work inside the selected objective. Multiple setups remain mixed; do not assign success to the final model alone or call every turn an attempt.
- Default to metadata and manual labels. Only after the user enables context suggestions may you use context already visible to the active agent to suggest category, difficulty or intent. Pass those separately with `--suggestions` and `--allow-context-suggestions`; the helper retains their source/confidence separately from reviewed values. Do not send raw rollout text to another model. A hosted active model is not device-only semantic processing.
- Never export source paths, project/account identities, raw session/turn IDs, conversation or reasoning text, tool arguments/results, instruction bodies or tool names. Use the helper's share projection, not a handwritten serialization of the private database or the local record.
- Respect actual file/tool/network permissions. A skill does not grant them. If logs or command execution are unavailable, explain the gap and offer a clearly labelled manual record (`manual`) or a preview in chat; do not fabricate telemetry. Cloud Codex, Claude Code and Cursor need separate tested adapters.

No global installation, permission change, external upload or deployment is implied by invoking this skill.
