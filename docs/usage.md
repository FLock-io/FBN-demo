# Using the three components

## Glossary

- FBN: FLock Benchmark Network. Task: one objective. Session: one conversation that may contain several objectives.
- Summary: a saved record of work, configuration and usage. Reviewed feedback: human answers about that work.
- JSON / CSV: structured text records / a text table. Source hash: a fingerprint identifying exact file contents.
- Skill: reusable agent instructions and helpers. Portable bundle: a generated ZIP archive that works outside this checkout.
- Evaluator: the model chosen to interpret saved evidence. CodexBar: an optional source of account usage, separate from session records.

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

To create new summaries, invoke [the skill](../fbn/task_summary/skill/SKILL.md) in the relevant conversation, or inspect its command help:

```bash
python3 -m fbn task-summary --help
python3 -m fbn batch-summary --help
```

Try a fictional whole-session batch:

```bash
python3 -m fbn batch-summary \
  --input fbn/task_summary/skill/examples/threads.csv \
  --sessions-dir fbn/task_summary/skill/examples/batch-sessions \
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

- **Prepare preview** freezes selected session versions and creates the outgoing payload without a model/network request.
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

Human feedback covers selected sessions; activity uses the displayed rolling window. Sessions using multiple configurations can appear in several rows. The task-category comparison uses separately captured tasks from `data/local/fbn.sqlite3`; those counts are not combined with session-derived activity.

Choose the illustrative example to explore fictional data. Missing personal results stay unavailable instead of falling back to examples.

## Portable use and recovery

Build with `python3 scripts/build_skill.py`, then extract `output/build/fbn-task-summary.zip`. Inside the extracted `fbn-task-summary/`, use its `SKILL.md` and `scripts/` helpers with an explicit private output directory. The bundle needs Python 3.9+ and does not need this checkout, the application server or CodexBar.

Saved-snapshot re-extraction remains available:

```bash
python3 scripts/reextract_sessions.py \
  --input-dir data/local/my-batch \
  --output-dir data/local/my-batch-reextracted
```

Use separate directories. This preserves original inputs and usage while updating the retained message interpretation. It cannot recover missing original messages or source metadata.
