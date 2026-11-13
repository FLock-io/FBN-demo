# Three-component architecture

## Glossary

- FBN: FLock Benchmark Network. Task: one objective. Session: one conversation potentially containing several tasks.
- OpenCode Desktop: an agent app that exports sessions. OpenCode Go: the service that runs FBN’s evaluator for those exports.
- pi: a coding-agent harness that saves each conversation as a JSONL session tree. Extension: a pi plug-in that adds a command.
- Configuration: reported model and reasoning setting. Reviewed feedback: explicit human answers, distinct from automatic interpretation.
- API: the interface between browser and server. Projection: a bounded view of saved data prepared for a screen.
- JSON / JSONL / SQLite: structured text records / one record per line / the local database format.
- Source hash: a content fingerprint. Snapshot: a fixed input copy used by one analysis run.
- Adapter: code translating a particular source or hosting environment into the application's format.
- Portable bundle: a generated ZIP archive containing summary instructions and executable dependencies.


## Unified session analysis

`fbn/session_analysis/` owns the canonical workflow. `capture/` reads source records; `summary/` preserves legacy capture/checkpoint behaviour; `analysis/` validates evidence and reduces outcomes; `transports/` executes model stages. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` retain existing private storage responsibilities. The old forwarding packages have been removed; all callers import these maintained modules directly. The detailed legacy workflow below remains available for maintenance.

The canonical path holds detailed inputs, narrative, evidence and assessment in memory. It resolves `skill/models.json` once and uses the same pinned evaluator for both requests. Codex uses `gpt-6-luna` with medium reasoning. OpenCode Desktop exports use OpenCode Go with `deepseek-v4.1-flash` and high reasoning. pi session files use the same Codex evaluator as Codex sessions, so their results stay comparable. Unsupported profiles, identity mismatches and unavailable runtimes fail without fallback. No-save applies to application-managed content; Codex is launched directly with ephemeral sessions and disabled history, without an added operating-system write block. Codex-managed runtime files are outside this guarantee. Work-model usage and evaluator usage remain separate. The local API at `/api/session-analysis/` invokes the same workflow; job state and detailed working data remain in memory; validated restricted results save to the chosen local folder.

A restricted `fbn-session-submission-1` record contains only allowlisted labels, numbers, Shanghai calendar dates for the observed work interval, and optional structured feedback. It excludes conversation, free-text narrative, quotes, source identities, paths, hashes and exact timestamps. This is a locally validated format; network ingestion compatibility has not been established. Restricted submissions save by default under `data/local/task-summary-YYYY-MM-DD/` with a sanitized session label and random suffix. The date uses Asia/Shanghai; `--session-name` overrides the source-filename label and `--no-save-submission` disables saving. Detailed content requires an independently requested owner-only `fbn-private-session-archive-1` archive. Existing source files, reviews and databases are never migrated.


## Components and dependencies

| Owner | Responsibilities | Dependencies |
|---|---|---|
| `fbn/session_analysis/capture/` | Read supported Codex logs, OpenCode Desktop exports (`opencode.py`) and pi session files (`pi.py`); extract conversation and source metadata, classify injected/control dialogue | Standard library |
| `.pi/extensions/fbn-session-analysis.ts` | pi command for the current conversation: supplies pi's own session file and a cutoff, asks the three feedback questions and starts the in-session command | pi extension API; the session-analysis launcher |
| `fbn/session_analysis/summary/` | Task/session records, commands, checkpoints, library selection, review persistence | Capture and shared feedback validation |
| `fbn/session_analysis/analysis/` pipeline modules | Normalise saved session JSON, extract evidence, assess it, validate references, reduce indicators and write reports | Standard library; optional chosen model transport |
| `fbn/session_analysis/service.py` | Validate requests, freeze selected inputs, start jobs, expose run progress/artifacts | Pipeline, summary library, run state and results reader |
| `fbn/session_analysis/run_state.py` | Persist attempts and successful-source hashes; report freshness | Library's source inventory and review digest |
| `fbn/session_analysis/results.py` | Validate saved run/record identities, match saved reviews, build bounded results and invalidate caches | Saved artifacts and library inventory |
| `fbn/dashboard/` | Prepare dashboard task data; retain separately captured task metadata and its existing feedback operations | Shared validation and source metadata parser |
| `fbn/app/` | Assemble services, enforce local access, dispatch browser requests, map public assets | The three components |
| `web/` | Render the three screens with shared navigation and source context | Local API or fictional hosted adapter |

All maintained Python lives in the `fbn` package. Analytics no longer changes Python's module search path to load a sibling package. Pipeline modules do not import summary-generation or dashboard code; the application service coordinates them through saved records and the library. Summary commands load before server modules, retaining standalone use.

The local Task Analytics page and the dashboard read validated restricted submissions through the same read-only interface. It scans the default folder saved in Task Summary settings and its subfolders. With no configured folder, it uses `task-summary-2026-11-05`. Task Analytics displays the analysis stored in each file. The dashboard compares the batch by automatic classification and reported model and reasoning settings. Older saved analytics are available as a separate dashboard source. The captured-task interfaces in `fbn/dashboard/captured_tasks.py` and `projection.py` remain available to existing callers.

## Record and storage boundaries

| Record | Scope | Producer / owner |
|---|---|---|
| `fbn-task-summary-1` | One reviewed objective range | Task summary |
| `fbn-session-summary-1` | One session, potentially multiple objectives | Task summary batch |
| `fbn-session-analytics-1` | Validated automatic assessment of one source session version | Task analytics |
| `fbn-reviewed-session-feedback-1` | Human answers matched by identity, revision and exact source hash | Summary selection, frozen into analytics inputs |
| `fbn-latest-session-analytics-1` | Bounded latest-results projection | Analytics results reader |
| `fbn-observatory-1` | Captured-task dashboard projection | Dashboard |

Private paths are unchanged:

- `data/local/task-summary-library/`: exact copies, index, settings, availability, review sources and human reviews.
- The library's `.analytics-state.json`: run metadata; code ownership is analytics even though the file stays beside existing library data.
- The library's `.analytics-snapshots/`: fixed inputs and matching human reviews for a job.
- `data/local/session-analytics/`: saved runs, evidence, reports and `.latest-run.json`.
- `data/local/fbn.sqlite3`: separately captured usage, task splits/links and task-level feedback.
- Chosen task/batch output folders: summary files and `.fbn-state.sqlite3` / `.fbn-batch-state.sqlite3` recovery checkpoints.

`--local-dir` selects one workspace for the server's capture, library and analysis services. Existing defaults remain unchanged. Source folders and source logs are never moved by the source-code restructure.

Task-only and unfinished records remain reviewable but are excluded from the session pipeline. A reviewed whole-session score must not become a task acceptance event. Captured usage and summary-derived activity may describe overlapping work; their totals remain separate.

## Review and analysis lifecycle

1. Load a local folder or selected file; validate supported record formats without modifying source summaries.
2. Save human reviews separately. Folder review writes `batch-review-result.json`; managed single-file reviews remain in the library. Identity, revision and source hash prevent attaching answers to changed content.
3. Mark eligible sessions available. Analytics uses the available set across folders rather than only the currently visible folder.
4. Freeze the selected versions and reviews for prepare/run. Prepare writes an outgoing preview without calling a model. Run uses the chosen model transport; failures and partial results remain visible.
5. Validate references and save reports. Changes to inputs, review sources, settings, run artifacts or active jobs invalidate result caches. Successful freshness is promoted only for a matching source digest.
6. Display the latest saved analysis and its human reviews. Dashboard views read these results without starting model execution.

The content policy `text-tools-v1` omits embedded image bytes and retains references. Repeated identical command-output fields use `output_aliases`; distinct output remains. The extraction rule version remains `rules-v3`. Historical skill invocation paths remain recognised in old conversation logs, even though their source folders are removed.

## Browser routes and hosting

Public addresses stay stable while source directories match component names:

| Route | Source / action |
|---|---|
| `/workflow.html` | `web/shared/workflow/` |
| `/batch-review/index.html` | `web/task-summary/` |
| `/` | `web/task-analytics/index.html`, saved results viewer |
| `/observatory/index.html` | `web/dashboard/` |
| `/plugin.html` | Shared redirect to task summary |
| `/task-analytics.html`, `/task-analytics/index.html` | Shared redirect to the saved results viewer |
| Six former `/observatory/01-…06-….html` concept addresses | Shared redirect to the consolidated dashboard |

`fbn/app/assets.py` is the exact allowlist used for local serving and hosted builds. Redirects preserve source/query context and fragments. Private files, source paths and directory traversal are not public routes.

The local server retains the existing summary, review, analytics, captured-task and export API addresses. Personal access is restricted to loopback. The hosted adapter in `web/shared/hosted.js` uses fictional data and browser-selected files; it cannot start local analytics or persist a private library. `api/demo.py` reconstructs fictional captured-task state per request. Deployment packages exclude private data and user documents.

## Packaging and historical reference

The skill's only maintained source is `fbn/session_analysis/skill/`. `scripts/build_skill.py` assembles its instructions, examples and selected maintained Python modules in memory. It writes a reproducible archive under ignored `output/build/`; executable copies and checksum manifests exist inside the generated archive only. Extracted bundles run independently of this checkout.

Old wrapper directories, duplicated executable trees, committed archives and unreachable concept implementations are removed. Git commit `03a3214` preserves the previous source. Dated documents in `docs/history/` explain earlier decisions and do not override this architecture.
