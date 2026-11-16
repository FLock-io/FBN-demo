# Using the three components

## Glossary

- FBN: FLock Benchmark Network. Task: one objective. Session: one conversation that may contain several objectives.
- Summary: a saved record of work, configuration and usage. Reviewed feedback: human answers about that work.
- JSON / CSV: structured text records / a text table. Source hash: a fingerprint identifying exact file contents.
- Skill: reusable agent instructions and helpers. Portable bundle: a generated ZIP archive that works outside this checkout.
- Evaluator: the model chosen to interpret saved evidence. CodexBar: an optional source of account usage, separate from session records.
- Source harness means the agent environment that produced the selected session.
- OpenCode Go is the model provider used to evaluate OpenCode Desktop exports.
- DSH means DeepSeek Harness Desktop, which exports a structured session log in a ZIP archive.
- An OpenCode variant is a named model setting. Reasoning effort is the configured level of reasoning.
- Model Context Protocol (MCP) is the interface OpenCode uses to call the local FBN tool.
- API key: the credential used to authenticate model requests.
- pi: a coding-agent harness that saves each conversation as a JSONL session file. Its branches form a tree; the last entry is the current position.
- pi extension: a TypeScript plug-in that adds a command to pi. Thinking level: pi's name for reasoning effort.


## Unified session analysis

`fbn/session_analysis/` owns the canonical workflow. `capture/` reads source records; `summary/` preserves legacy capture/checkpoint behaviour; `analysis/` validates evidence and reduces outcomes; `transports/` executes model stages. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` retain existing private storage responsibilities. The old forwarding packages have been removed; all callers import these maintained modules directly. The detailed legacy workflow below remains available for maintenance.

The canonical path holds detailed inputs, narrative, evidence and assessment in memory. It resolves `skill/models.json` once and uses the pinned profile for both requests. Codex sources use `gpt-6-luna` with medium reasoning via Codex. OpenCode and DSH sources use `deepseek-v4.1-flash` with high reasoning via OpenCode Go. pi sources use the Codex profile. Unsupported profiles, identity mismatches and unavailable runtimes fail without fallback. No-save applies to application-managed content. The Codex evaluator launches directly with ephemeral sessions and disabled history. Codex-managed runtime files are outside this guarantee. Work-model usage and evaluator usage remain separate. The local API at `/api/session-analysis/` invokes the same workflow; job state and detailed working data remain in memory; validated restricted results save to the chosen local folder.

A restricted `fbn-session-submission-1` record contains only allowlisted labels, numbers, Shanghai calendar dates for the observed work interval, and optional structured feedback. It excludes conversation, free-text narrative, quotes, source identities, paths, hashes and exact timestamps. This is a locally validated format; network ingestion compatibility has not been established. Restricted submissions save by default under `data/local/task-summary-YYYY-MM-DD/` with a sanitized session label and random suffix. The date uses Asia/Shanghai; `--session-name` overrides the source-filename label and `--no-save-submission` disables saving. Detailed content requires an independently requested owner-only `fbn-private-session-archive-1` archive. Existing source files, reviews and databases are never migrated.

```bash
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --save-submission submission.json
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --save-private-archive private-session-archive.json
```

In OpenCode Desktop 2.2.6, invoke `@fbn-session-analysis-opencode` in the conversation you want to summarize. The local MCP tool takes the session ID from OpenCode, verifies it against the export, and analyzes the turns completed before the invocation. OpenCode presents the three feedback questions together in the same conversation. Submit the form to include your answers in the same restricted report. Choose Skip for individual questions or to submit without feedback. Dismissing the form defers the save. The skill can save to an explicitly requested directory or return a preview. An unavailable session, an ID mismatch, or a session with no completed turns stops the run.

To make the skill and tool available across projects, add the following entries to the OpenCode user configuration. Replace `/absolute/path/to/FBN-demo` with the checkout path, then reload OpenCode configuration.

```json
{
  "skills": ["/absolute/path/to/FBN-demo/.opencode/skills"],
  "mcp": {
    "servers": {
      "fbn": {
        "type": "local",
        "command": ["python3", "-B", "-m", "fbn.session_analysis.opencode_mcp"],
        "cwd": "/absolute/path/to/FBN-demo",
        "codemode": false,
        "timeout": 1200000
      }
    }
  }
}
```

The Desktop tool uses `FBN_OPENCODE_GO_API_KEY` if set. Otherwise it uses the OpenCode Go API key already configured in Desktop. The raw export stays in memory.

For batch analysis of a separately selected, completed OpenCode Desktop conversation, export it as native V2 JSON and run:

```bash
python3 -m fbn session-analysis --mode batch --source-harness opencode --session-file EXPORT_FILE
```

The reader uses recorded message order and turn boundaries. It retains the recorded work model, provider and variant when available. If the export lacks a valid reasoning effort, the saved report uses a recognized variant such as `max` as the work model's `reasoning_effort`. Reasoning effort is `unknown` when neither field supplies a recognized level. Set `FBN_OPENCODE_GO_API_KEY` in the environment to authenticate. The source selects the OpenCode Go evaluator automatically. The optional `--harness opencode-go` makes that selection explicit. The restricted evaluator metadata records its own requested reasoning effort and indicates whether the provider reported the expected model ID.

### pi sessions

pi sessions are judged by the same Codex evaluator as Codex sessions (`gpt-6-luna`, medium reasoning), so Codex must be installed and signed in. pi's own model is never used for the analysis.

To analyse the current pi conversation, load the extension `.pi/extensions/fbn-session-analysis.ts`. pi discovers it automatically when it runs inside this checkout and the project is trusted. To use it in any project, add its absolute path to `~/.pi/agent/settings.json`, then run `/reload` or restart pi:

```json
{ "extensions": ["/absolute/path/to/FBN-demo/.pi/extensions/fbn-session-analysis.ts"] }
```

Then type `/fbn-session-analysis` in the conversation. Add `no-save` for a preview only, or an absolute directory to save there. The command waits for pi to become idle and takes pi's own session file and the current time as the cutoff. It analyses the turns completed before the command. The restricted preview appears above the editor, and the three feedback questions appear as pi menus. Each question can be skipped. Dismissing a menu defers the run and saves nothing. The command itself adds nothing to the conversation, and the model never chooses the session. It needs pi's interactive or RPC mode. Set `FBN_SESSION_ANALYSIS_LAUNCHER` to an extracted bundle's `scripts/fbn_session_analysis.py` when the extension is used without this checkout, and `FBN_PYTHON` to choose the Python executable.

For batch analysis of saved pi sessions (`~/.pi/agent/sessions/--<project path>--/<timestamp>_<id>.jsonl`), run:

```bash
python3 -m fbn session-analysis --mode batch --source-harness pi --session-file SESSION_FILE --session-name LABEL
```

Use `--session-name` because pi filenames contain the session identifier. The reader accepts session format versions 1 to 3. It follows the current branch from the last entry back to the start; abandoned branches, thinking text, tool results, compaction and branch summaries, and extension messages are excluded. Skill instructions expanded from `/skill:name` are excluded, but the words typed after them are kept. Turns that ran FBN itself are excluded. A turn runs from a user request to the agent's closing reply. Messages sent while the agent is working, and automatic retries, stay in the same turn. In batch mode an unfinished final turn defers the run; in-session mode excludes it. The recorded provider and model come from each reply, and reasoning effort comes from pi's thinking level (`off` is recorded as `none`). Input tokens include cache reads and writes. pi includes reasoning in output tokens without a separate count, so reasoning tokens remain unknown and work usage is marked partial. pi records no permission settings.

Restricted submission saving defaults on; detailed archive saving defaults off. `--save-submission` accepts an optional file path; the bare flag uses the default. Both save choices remain independent. Use `--no-save-submission` for a memory-only preview, `--session-name LABEL` for the local filename, or `--submission-root DIRECTORY` to replace the default `data/local` root. `--session-file` can repeat; `--sessions-dir` and `--session-list` (a JSON array of selected paths) explicitly remain batch mode even for one session. For multiple inputs, automatic destinations remain dated folders with session labels and unique random suffixes. Explicit save destinations are directories with ordinal filenames. `--config` selects a complete validated project configuration, never credentials or inherited chat settings. Run `--help` for all options.

Codex and pi in-session use requires one source and `--mode in-session --cutoff-at ISO_TIMESTAMP --feedback-stdin`; add `--source-harness pi` for a pi session file. Select the source in the invoking harness and capture the cutoff before invocation; never let the child discover its own session. The process emits a restricted preview and the three existing questions once, then retains working data in memory while the harness collects answers. Send a JSON line with `will_use` (true/false/null), `happy_with_work` (positive/neutral/negative/null) and `worked_score` (1–5/null), or the JSON value `null` for explicit skip. No reply or end of input defers publication. `--feedback-json` supplies an explicit answer set for noninteractive harness handoffs.

Batch mode never interviews the user. Load a restricted submission in the existing task-summary reviewer to add feedback; downloading preserves its random identity and increments its revision. This path does not save a source sidecar or create a synthetic conversation. Automatic judgments remain separate. Existing private reviews require exact identity/revision/fingerprint matching and stale reviews remain unavailable.

Use `--operation prepare` for a configuration-only preview without model calls or outgoing packet files. `--operation validate --submission-file FILE` validates a restricted record; `--operation report` renders the same restricted JSON; `--operation feedback --submission-file FILE --feedback-json JSON` updates only feedback and saves the revised restricted file in place by default; `--save-submission OTHER_FILE` selects another file and `--no-save-submission` disables that save. Reading a submission never restores detailed evidence. A new default invocation rereads and recomputes. An explicitly saved archive can be supplied with `--resume-archive FILE`; matching completed stages reuse only when eligible work, profile, prompts, contracts and code still match. A partial archive cannot become a submission until assessment completes. Overlong inputs defer without truncation.

### DeepSeek Harness Desktop

For a saved conversation, use **Download session log** in DSH's session menu or enter `/export` in that chat. The reader supports the version 4 ZIP produced by DSH Desktop 0.2.2-rc.2. Pass the original ZIP. FBN reads its root conversation and keeps attachment references without loading the attached files. Recorded usage can be partial. DSH's native ZIP filename contains a session ID, so FBN uses a generic default name for the resulting report.

```bash
python3 -m fbn session-analysis --source-harness dsh --session-file EXPORT_FILE
```

For the command-line workflow, set `FBN_OPENCODE_GO_API_KEY` in the process environment. To review the generated JSON or add feedback, open it in FBN's Task Summary view.

For the current chat, use the `fbn-session-analysis-dsh` skill with the Desktop Standard preset. DSH discovers it from `.dsh/skills` in the FBN workspace. To make it available across workspaces, link the skill into the DSH home directory (default `~/.dsh`). Replace the checkout path in the following command.

```bash
mkdir -p ~/.dsh/skills
ln -s /absolute/path/to/FBN-demo/.dsh/skills/fbn-session-analysis-dsh ~/.dsh/skills/fbn-session-analysis-dsh
```

Select the skill or ask DSH to use `fbn-session-analysis-dsh` in the conversation you want to analyse. DSH passes that conversation's ID to Bash. The skill opens the matching local log, freezes turns that ended before the invocation and presents three feedback questions in the same chat. Answer or explicitly skip to continue. Dismissing the questions defers the run. Ask for preview only or specify an absolute output folder. In Workspace Write mode, a save outside the chat's workspace requires DSH to allow that directory. The helper checks write access before asking for feedback or running the evaluator. If it reports `output_permission_denied`, use a writable folder, authorise the requested directory through DSH, or request a preview.

The current-chat helper reads DSH's version 4 log from its local sessions directory. It uses `zstd` for compressed logs. Make `zstd` available on the Bash search path if needed. The evaluator uses `FBN_OPENCODE_GO_API_KEY` when set and otherwise checks the existing local OpenCode Go credential from OpenCode Desktop. If you previously registered the FBN slash-command plugin, remove its entry from the Desktop profile patch before reloading Desktop.


## Start the application

Run commands from the repository root:

```bash
python3 run.py
```

Default address: `http://127.0.0.1:8775`. The four navigation items are shared workflow help, task summary, task analytics and dashboard. Use `--port 8786` for another port. Ctrl+C stops the service. Restart an existing service after updating code.

By default, capture imports seven days and refreshes every 60 seconds. `--interval 0` disables periodic refresh after the initial import. `--codex-home` and `--helper` select source locations; the default helper is the installed CodexBar application. An unavailable source retains last-good captured data.

`--local-dir` selects a separate private workspace for capture, the summary library and analytics together. Avoid reusing a personal workspace for tests.

## 01 Task summary

Open `/batch-review/index.html?mode=actual&source=personal`. The page opens `task-summary-2026-11-05` when present unless another default is saved in Settings. Enter a folder path and click **Load folder** to review supported summaries in that folder and all its subfolders. The list shows paths relative to the chosen folder, so files with the same name are easy to tell apart. Symbolic links within the folder are skipped. You can also open one summary file. Restricted submissions show the saved summary information and automatic classification. A conversation is shown when the record contains one.

Save optional answers about reuse, satisfaction and whether the result worked. Unanswered fields stay unknown. In a local folder, restricted submissions save the three answers inside the selected summary file. For a browser-selected restricted file, download the revised summary to keep the answers. Legacy folder reviews are saved in a `batch-review-result.json` beside the summaries they cover. Opening a parent folder also loads these reviews from its subfolders. Legacy single-file reviews and explicitly available inputs persist in `data/local/task-summary-library/`. Matching uses summary identity, revision and exact source hash.

Mark eligible sessions **available for analytics**, individually or in bulk. The selection covers available sessions across folders. Task-only and unfinished records remain reviewable but do not enter the current session pipeline. Removing/resetting library content affects managed copies; it does not remove original source folders. Previously generated reports have their own lifecycle.

To create new summaries, invoke [the skill](../fbn/session_analysis/skill/SKILL.md) in the relevant conversation, or inspect its command help:

```bash
python3 -m fbn task-summary --help
python3 -m fbn batch-summary --help
```

Try a fictional whole-session batch:

```bash
python3 -m fbn batch-summary \
  --input fbn/session_analysis/skill/examples/threads.csv \
  --sessions-dir fbn/session_analysis/skill/examples/batch-sessions \
  --output-dir data/local/batch-summary-example
```

An unchanged rerun skips existing records. Personal input can be a private CSV/JSON list of conversation links; omit `--sessions-dir` to resolve locally saved/archived records. Links do not download cloud conversations. Detailed summaries may contain private conversation/tool content; keep their output private.

For a separate folder-review server:

```bash
python3 scripts/review_batch.py /path/to/private/summaries --port 8786
```

This serves the shared reviewer and saves folder reviews; use the complete application for the persistent library and analytics.

## 02 Task analytics

Open `/?mode=actual&source=personal` to inspect the analysis embedded in summaries under the default folder saved in Task Summary settings. It includes subfolders and falls back to `data/local/task-summary-2026-11-05` when no default is saved. The batch overview compares session counts, primary categories, difficulty and reasoning levels by work model. A session counts once per model it used, so model totals can overlap. Choose a session to see its saved classification, outcomes, interaction signals, processing coverage and human feedback. Reload the page to read changes saved by the summary reviewer.

Use the standalone analytics commands for older detailed summaries and reports:

```bash
python3 -m fbn analytics --help
python3 -m fbn analytics prepare \
  --input-dir data/local/batch-summary-example \
  --output-dir data/local/session-analytics/example
python3 -m fbn analytics validate \
  --output-dir data/local/session-analytics/example
python3 -m fbn analytics report \
  --output-dir data/local/session-analytics/example
```

`validate` and `report` require a completed or partially completed saved run with assessments. These commands make no model calls. Use `run --help` for automated execution settings. Report regeneration can refresh matching human reviews without rerunning assessments.

## 03 Dashboard

Open `/observatory/index.html?source=personal`. When the local workspace contains `task-summary-2026-11-05`, the dashboard opens that batch by default. Use **Session window** in Aggregate experience to view the full batch or the last 7, 14, or 30 days. The dashboard uses the work date in each summary file and counts calendar days through today in Shanghai. Usage and feedback both cover those same sessions. Summaries without a work date appear in the full batch. The comparison view shows reuse, satisfaction and worked scores by model and reasoning setting. Open Task Analytics or Task Summary to see feedback for an individual session. Reload the dashboard to pick up saved changes.

Choose saved analytics in the evidence source menu to inspect the older selection and its rolling activity windows. The adjustable aggregate combines relative work-turn activity with the human worked score when both inputs are available. It describes one participant's experience.

In the older saved analytics view, human feedback and task classifications cover all analyzed sessions, while activity uses the displayed rolling window. Sessions using multiple configurations can appear in several rows. The task type × complexity comparison shows matching session counts and mean worked-as-intended review scores for each type and complexity combination. Missing classifications remain unknown. Missing scores remain unavailable.

Choose the illustrative example to explore fictional data. Missing personal results stay unavailable instead of falling back to examples.

## Portable use and recovery

Build with `python3 scripts/build_skill.py`, then extract `output/build/fbn-session-analysis.zip`. Inside the extracted `fbn-session-analysis/`, use its `SKILL.md` and `scripts/` helpers with an explicit private output directory. The bundle needs Python 3.9+ and does not need this checkout, the application server or CodexBar.

Saved-snapshot re-extraction remains available:

```bash
python3 scripts/reextract_sessions.py \
  --input-dir data/local/my-batch \
  --output-dir data/local/my-batch-reextracted
```

Use separate directories. This preserves original inputs and usage while updating the retained message interpretation. It cannot recover missing original messages or source metadata.
