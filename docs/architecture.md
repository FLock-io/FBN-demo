# Implemented repository architecture

## Glossary

- FBN: FLock Benchmark Network. Task / session: one user objective / one conversation that may contain several objectives.
- Companion: local usage capture and task enrichment. Observatory: the six task/model dashboard views.
- Skill: reusable instructions and tools; its generated runtime works outside this repository.
- Projection: selected fields derived from a record. Schema: a record format and its field rules.
- API / CLI / CI: web interface / command-line interface / automated repository checks.
- JSON / JSONL / SQLite: structured records / one JSON record per line / local database format.
- Checkpoint: private state used for revisions, attribution and recoverable writes.
- Vercel: the fictional-demo hosting platform. ZIP: the portable archive format.

Updated 22 October 2026. This describes the implemented organization; [the original structure proposal](REPOSITORY_STRUCTURE.md) records the rationale and remaining functional backlog.

## Owners and dependencies

| Owner | Responsibility | Dependencies |
|---|---|---|
| `fbn/capture/` | Metadata parser, CodexBar adapter and separate detailed-conversation extraction | Python standard library; no web service or companion database |
| `fbn/feedback.py` | Shared reviewed-feedback validation | Capture timestamps and standard library |
| `fbn/summaries/` | Single-task records, whole-session batches, commands and separate private journals | Capture and feedback; no companion imports, model calls or network operations |
| `fbn/companion/` | Metadata persistence, enrichment, dashboard projection and local server | Capture, feedback, fictional fixture and stable asset map |
| `web/` | One browser interface organized by screen; separate preview and saved-data renderers | Existing local API or fictional hosted adapter |
| `api/demo.py` | Temporary reconstruction of one visitor's fictional state | Companion engine; never runs collection |
| `skills/fbn-task-summary/` | Portable instructions, examples and generated runtime | Runtime built from selected `fbn/` modules by `scripts/build_skill.py` |
| `collector/`, `FBN-summary-skill/` | Thin compatibility commands/imports | Forward to maintained code; no second implementation |

`run.py` and `python3 -m fbn serve` start the same companion. Task and batch dispatch load their own modules before companion imports, keeping the standalone path independent of Unix file locks, CodexBar and the server. Existing `python3 -m collector` commands are wrappers.

## Browser source and stable routes

`fbn/companion/assets.py` is the single source-to-URL map used by the local server and `scripts/build_hosted.py`.

| Maintained source | Browser route or asset |
|---|---|
| `web/enrichment/index.html`, `app.js` | `/`, `/index.html`, `/app.js` |
| `web/shared/` | `/style.css`, `/modes.css`, `/modes.js` |
| `web/workflow/` | `/workflow.html`, `/workflow.css` |
| `web/capabilities/` | `/plugin.html`, `/plugin.css`, `/plugin.js` |
| `web/observatory/` | `/observatory/*` |
| `web/adapters/hosted.js` | `/hosted.js`, injected only into built HTML |

Source directory names are not additional public routes. The resolver rejects paths outside each allowed source boundary. The hosted build outputs the same paths under ignored `public/`; HTML gains the fictional adapter without altering local source pages. The Vercel entry remains `api/demo.py` and its configuration packages `fbn/` plus the fictional fixture. Skill files, archives and private state are excluded from deployment.

## Data flow and contracts

The companion parses local metadata into `data/local/fbn.sqlite3`, preserving feedback, splits, links, labels and last-good source snapshots. `/api/observatory` projects that data into six saved-data dashboard views. The detailed summary path reads the same supported log shapes plus visible conversation content, saving files with independent checkpoints. No summary-file importer exists.

| Format | Scope | Current producer |
|---|---|---|
| `fbn-summary-1` | Companion dataset export | `fbn.companion.engine.redacted_export` |
| `fbn-observatory-1` | Companion dashboard projection | `fbn.companion.dashboard.dashboard_data` |
| `fbn-task-summary-1` | One reviewed task range in one chat | `fbn.summaries.task`, `fbn.summaries.cli` |
| `fbn-session-summary-1` | One session, potentially multiple tasks | `fbn.summaries.batch` |

Task and batch outputs use `.fbn-state.sqlite3` and `.fbn-batch-state.sqlite3`, respectively, under the chosen private output directory. Their identities, file permissions, frozen-task behavior and recovery semantics are preserved through the reorganization. Existing private data is not relocated or migrated.

Detailed task content and its redacted projection share a format name; a future importer must validate field presence, scope and coverage. Whole-session records must not become a single task by assumption. Summary/log overlap needs explicit identity joins before aggregation. These remain functional follow-ups.

## Packaging and verification

`scripts/build_skill.py` copies the allowlisted capture/summary package hierarchy into `skills/fbn-task-summary/scripts/fbn/`. Generated `fbn_capture/` aliases preserve older Python imports. The source and portable launchers use the same package namespace. The manifest hashes generated runtime files. The archive at `dist/fbn-task-summary.zip` has fixed metadata for repeatable builds and contains only instructions, reference, fictional examples, launchers and selected runtime files.

`--check` compares maintained source, generated runtime, manifest and actual ZIP member names/content, including duplicate/extra members. The archive remains committed at its new location so a clone still carries the distributable artifact. Runtime changes and packaged-guide changes require rebuilding it.

All tests live in importable groups under `tests/`; normal recursive discovery sees every Python test. `python3 scripts/check.py` runs them, dashboard-loader checks, archive/runtime checks, privacy checks and syntax checks for all web JavaScript. `.github/workflows/check.yml` runs the same command on Python 3.9 and 3.12. A local pass is not proof of a completed hosted CI run or a deployment.

## Documentation and remaining work

The root README is the entry point; GOAL_STATE is the current board; this file describes implemented dependencies. `docs/guides/` owns operating instructions; `docs/history/` preserves dated plans and evidence. History paths describe earlier layouts and do not override current guides.

The next functional slice is validated local summary inspection, then reviewed task/dashboard import with duplicate-usage protection. Session segmentation, generative batch accounts, receiving infrastructure, other agent environments, fuller configuration history and attributable task cost remain separate work. A directory move does not establish those features.
