# FBN task workflow

## Glossary

- FBN: FLock Benchmark Network.
- Task: one user objective. Session: one conversation, which may contain several tasks.
- Summary: a saved account of the conversation, reported model setup, usage and outputs.
- Reviewed feedback: answers supplied by a person; separate from automatic interpretation.
- Configuration: the reported model and reasoning setting used for the work.
- JSON / JSONL / CSV: structured text records / one record per line / a text table.
- API: the interface used by browser pages to request local data or actions.
- Skill: reusable agent instructions and summary helpers. Portable bundle: a generated ZIP archive containing the skill and its required executable code.
- Fixture: fictional input for examples and tests. Vercel: the platform used for the fictional hosted demonstration.

## Three components, one application

This repository captures work, reviews the evidence, analyses selected sessions and displays comparisons. One Python application serves all three components; the browser uses plain JavaScript and shared navigation.

```text
Local conversations or saved summary files
                    ↓
01 Task summary: capture → inspect → review → select
                    ↓
02 Task analytics: prepare → analyse → validate → save
                    ↓
03 Dashboard: aggregate → compare → explore
```

| Component | Responsibility | Maintained source | Browser source |
|---|---|---|---|
| Task summary | Create task/session records, inspect files, save human reviews, manage the private library and analytics selection | `fbn/task_summary/` | `web/task-summary/` |
| Task analytics | Analyse selected session versions, validate evidence, count activity, track runs and load saved results | `fbn/task_analytics/` | `web/task-analytics/` |
| Dashboard | Present saved activity and feedback, compare configurations and show separately captured task outcomes | `fbn/dashboard/` | `web/dashboard/` |

The workflow overview is shared help, rather than a fourth component. Task summaries remain reviewable, but the current analytics pipeline accepts **whole-session summaries only**. A session is never treated as one reviewed task by assumption.

## Start locally

Python **3.9+**, including its standard library, runs the application and summary helpers. No package installation is required. Local capture uses macOS/Unix file locking and optionally the installed CodexBar usage monitor. Development checks also require Node.js.

From the repository root:

```bash
python3 run.py
```

Open the [workflow](http://127.0.0.1:8775/workflow.html), [task summary](http://127.0.0.1:8775/batch-review/index.html?mode=actual&source=personal), [task analytics](http://127.0.0.1:8775/?mode=actual&source=personal), or [dashboard](http://127.0.0.1:8775/observatory/index.html?source=personal).

Use `--port 8786` for another port; `--help` lists source and refresh options. The personal server binds to `127.0.0.1`. Restart an existing server after updating the source layout. `python3 -m fbn serve` starts the same application.

In task summary, open a folder or one saved file, review the result, and mark eligible session summaries available for analytics. In task analytics, prepare a preview or run analysis, then inspect the saved results. The dashboard reads those results and reviews. Changes to selected summaries or feedback mark existing analysis stale.

## Source and local data

```text
FBN-demo/
├── fbn/
│   ├── task_summary/      # Capture, records, review, library and skill instructions
│   ├── task_analytics/    # Pipeline, execution, run state and saved results
│   ├── dashboard/         # Comparisons and separately captured task data
│   ├── app/               # Startup support, local server and browser asset routes
│   └── shared/            # Shared feedback validation
├── web/                   # task-summary/, task-analytics/, dashboard/, shared/
├── tests/                 # Matching component groups and integration checks
├── docs/                  # Architecture, usage, development and selected history
├── scripts/               # Build and verification commands
├── data/fixtures/         # Fictional examples
├── data/local/            # Ignored private data; existing paths are preserved
├── api/                   # Thin fictional hosted-demo entry point
└── README.md, AGENTS.md, run.py and project configuration
```

Private summaries and their processing checkpoints remain under the chosen output folder. The persistent selection library remains in `data/local/task-summary-library/`; analysis remains in `data/local/session-analytics/`; captured task metadata and feedback remain in `data/local/fbn.sqlite3`. The dashboard's task-category comparison uses that database as a separate input. Its counts are not added to session-analytics counts.

Source folders, saved reviews, identity/revision fields and existing local data formats have not been migrated. `--local-dir` selects a separate workspace for capture, the summary library and analytics together.

## Summary skill and command-line workflows

The single maintained skill is [fbn/task_summary/skill/SKILL.md](fbn/task_summary/skill/SKILL.md). Invoke it explicitly after a task, or use the command-line helpers:

```bash
python3 -m fbn task-summary --help
python3 -m fbn batch-summary --help
python3 -m fbn analytics --help
```

The [usage guide](docs/usage.md) includes a runnable fictional batch, folder review, saved-result validation and report regeneration. To create a portable skill archive:

```bash
python3 scripts/build_skill.py
```

This generates ignored `output/build/fbn-task-summary.zip` directly from maintained source. Generated executable copies and archives are not committed. The obsolete `FBN-summary-skill/`, `collector/`, root `skills/` and standalone `session-analytics/` source folders have been removed. Their previous implementation is recoverable from Git commit `03a3214`.

## Personal use and fictional demonstration

Local use can read private saved conversations and persist reviews. Running analytics sends the retained evidence to the chosen evaluator; preparing, validating and regenerating reports do not call a model. Human ratings and model interpretations remain distinct. Reported configuration is not independent proof of which provider served a model.

The [hosted demonstration](https://fbn-demo.vercel.app) uses fictional dashboard inputs. Browser-selected summary files remain in page memory and reviews can be downloaded; the hosted service cannot persist a personal library, read local folders or launch analytics. The recorded address does not establish that this revision is deployed.

## Documentation and checks

- [Usage](docs/usage.md): operate the three components and their command-line tools.
- [Architecture](docs/architecture.md): ownership, data boundaries, dependencies and routes.
- [Development](docs/development.md): checks, portable builds and fictional hosting.
- [Historical reference](docs/history/README.md): dated designs and checkpoints; earlier source is in Git.

Run the complete verification with `python3 scripts/check.py`. It includes component and integration tests, browser-code tests, JavaScript syntax, a temporary portable build and maintained-source privacy checks. Server tests need permission to bind temporary local ports. No deployment is performed by this command.
