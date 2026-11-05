# Using the three components

## Glossary

- FBN: FLock Benchmark Network. Task: one objective. Session: one conversation that may contain several objectives.
- Summary: a saved record of work, configuration and usage. Reviewed feedback: human answers about that work.
- JSON / CSV: structured text records / a text table. Source hash: a fingerprint identifying exact file contents.
- Skill: reusable agent instructions and helpers. Portable bundle: a generated ZIP archive that works outside this checkout.
- Evaluator: the model chosen to interpret saved evidence. CodexBar: an optional source of account usage, separate from session records.


## Unified session analysis

`fbn/session_analysis/` owns the canonical workflow. `capture/` reads source records; `summary/` preserves legacy capture/checkpoint behaviour; `analysis/` validates evidence and reduces outcomes; `transports/` executes model stages. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` retain existing private storage responsibilities. The old forwarding packages have been removed; all callers import these maintained modules directly. The detailed legacy workflow below remains available for maintenance.

The canonical path holds detailed inputs, narrative, evidence and assessment in memory. It resolves `skill/models.json` once and uses exactly `gpt-6-luna` / medium for both requests. Unsupported profiles, identity mismatches and unavailable runtimes fail without fallback. No-save applies to application-managed content; Codex is launched directly with ephemeral sessions and disabled history, without an added operating-system write block. Codex-managed runtime files are outside this guarantee. Work-model usage and evaluator usage remain separate. The local API at `/api/session-analysis/` invokes the same workflow; job state and detailed working data remain in memory; validated restricted results save to the chosen local folder.

A restricted `fbn-session-submission-1` record contains only allowlisted labels, numbers and optional structured feedback. It excludes conversation, free-text narrative, quotes, source identities, paths, hashes and exact timestamps. This is a locally validated format; network ingestion compatibility has not been established. Restricted submissions save by default under `data/local/task-summary-YYYY-MM-DD/` with a sanitized session label and random suffix. The date uses Asia/Shanghai; `--session-name` overrides the source-filename label and `--no-save-submission` disables saving. Detailed content requires an independently requested owner-only `fbn-private-session-archive-1` archive. Existing source files, reviews and databases are never migrated.

```bash
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --save-submission submission.json
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --save-private-archive private-session-archive.json
```

Restricted submission saving defaults on; detailed archive saving defaults off. `--save-submission` accepts an optional file path; the bare flag uses the default. Both save choices remain independent. Use `--no-save-submission` for a memory-only preview, `--session-name LABEL` for the local filename, or `--submission-root DIRECTORY` to replace the default `data/local` root. `--session-file` can repeat; `--sessions-dir` and `--session-list` (a JSON array of selected paths) explicitly remain batch mode even for one session. For multiple inputs, automatic destinations remain dated folders with session labels and unique random suffixes. Explicit save destinations are directories with ordinal filenames. `--config` selects a complete validated project configuration, never credentials or inherited chat settings. Run `--help` for all options.

In-session use requires one source and `--mode in-session --cutoff-at ISO_TIMESTAMP --feedback-stdin`. Select the source in the invoking harness and capture the cutoff before invocation; never let the child discover its own session. The process emits a restricted preview and the three existing questions once, then retains working data in memory while the harness collects answers. Send a JSON line with `will_use` (true/false/null), `happy_with_work` (positive/neutral/negative/null) and `worked_score` (1–5/null), or the JSON value `null` for explicit skip. No reply or end of input defers publication. `--feedback-json` supplies an explicit answer set for noninteractive harness handoffs.

Batch mode never interviews the user. Load a restricted submission in the existing task-summary reviewer to add feedback; downloading preserves its random identity and increments its revision. This path does not save a source sidecar or create a synthetic conversation. Automatic judgments remain separate. Existing private reviews require exact identity/revision/fingerprint matching and stale reviews remain unavailable.

Use `--operation prepare` for a configuration-only preview without model calls or outgoing packet files. `--operation validate --submission-file FILE` validates a restricted record; `--operation report` renders the same restricted JSON; `--operation feedback --submission-file FILE --feedback-json JSON` updates only feedback and saves the revised restricted file in place by default; `--save-submission OTHER_FILE` selects another file and `--no-save-submission` disables that save. Reading a submission never restores detailed evidence. A new default invocation rereads and recomputes. An explicitly saved archive can be supplied with `--resume-archive FILE`; matching completed stages reuse only when eligible work, profile, prompts, contracts and code still match. A partial archive cannot become a submission until assessment completes. Overlong inputs defer without truncation.


## Start the application

Run commands from the repository root:

```bash
python3 run.py
```

Default address: `http://127.0.0.1:8775`. The four navigation items are shared workflow help, task summary, task analytics and dashboard. Use `--port 8786` for another port. Ctrl+C stops the service. Restart an existing service after updating code.

By default, capture imports seven days and refreshes every 60 seconds. `--interval 0` disables periodic refresh after the initial import. `--codex-home` and `--helper` select source locations; the default helper is the installed CodexBar application. An unavailable source retains last-good captured data.

`--local-dir` selects a separate private workspace for capture, the summary library and analytics together. Avoid reusing a personal workspace for tests.

## 01 Task summary

Open `/batch-review/index.html?mode=actual&source=personal`. Select a folder or one supported summary file. Inspect the request, outputs and conversation; save optional answers about reuse, satisfaction and whether the result worked. Unanswered fields stay unknown.

Folder reviews are saved as `batch-review-result.json` beside the source summaries. Original summary files remain unchanged. Single-file reviews and explicitly available inputs persist in `data/local/task-summary-library/`. Matching uses summary identity, revision and exact source hash; changed files require a new selection/review match.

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

Open `/?mode=actual&source=personal`. Expand **Analysis configuration** to choose an evaluator and reasoning setting. The default is `gpt-6-luna`, medium reasoning, using the local Codex transport.

- **Clear analytics data** asks for confirmation, then deletes saved runs and reports under `data/local/session-analytics/`, frozen analytics inputs and run history. Session summaries, selections and reviews are kept. Clearing is blocked during an active operation. Custom command-line output folders are outside this cleanup.
- **Run analytics** sends retained conversation evidence and optional tool excerpts to the chosen evaluator. This may contain private information.
- Saved results show evidence, processing coverage, human reviews and automatic interpretations separately. Changes to selected inputs or reviews mark them stale.

The latest saved result loads without running a model. Run progress continues while configuration is collapsed. Failed/partial runs remain visible and do not count as a current successful analysis.

Standalone commands use the same pipeline:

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

`validate` and `report` require a completed or partially completed saved run; a prepare-only directory has no assessments to validate/report. These commands make no model calls. Use `run --help` for automated execution settings. Report regeneration can refresh matching human reviews without rerunning assessments. The current application can also regenerate a report for its selected saved output.

## 03 Dashboard

Open `/observatory/index.html?source=personal`. Inspect rolling activity, reviewed scores and configuration comparisons. The adjustable aggregate combines relative work-turn activity with the human worked score; both inputs must exist. It is a descriptive personal measure, not a community quality benchmark.

Human feedback covers selected sessions; activity uses the displayed rolling window. Sessions using multiple configurations can appear in several rows. The task type × complexity comparison uses automatic classifications from saved session analytics. Each selected configuration shows matching session counts and mean worked-as-intended review scores for each type/complexity combination. Missing classifications remain unknown; missing scores remain unavailable. These counts cover all analyzed sessions, independently of the usage window.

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
