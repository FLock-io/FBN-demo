# Implemented repository architecture

## Glossary

- Content policy: the versioned storage rules for summary content; `text-tools-v1` omits image bytes and repeated output.
- Embedded image bytes: image contents encoded inside a summary, rather than a reference to an image file.
- Output alias: a field name pointing to an identical retained output; stored in `output_aliases`.

- FBN: FLock Benchmark Network. Task / session: one user objective / one conversation that may contain several objectives.
- Companion: local usage capture and task enrichment. Observatory: the consolidated model dashboard.
- Skill: reusable instructions and tools; its generated runtime works outside this repository.
- Projection: selected fields derived from a record. Schema: a record format and its field rules.
- API / CLI / CI: web interface / command-line interface / automated repository checks.
- JSON / JSONL / SQLite: structured records / one JSON record per line / local database format.
- Checkpoint: private state used for revisions, attribution and recoverable writes.
- Vercel: the fictional-demo hosting platform. ZIP: the portable archive format.

Updated 25 October 2026. This describes the implemented organization; [the original structure proposal](REPOSITORY_STRUCTURE.md) records the rationale and remaining functional backlog.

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
| `session-analytics/` | Independent saved-session analysis, model transport, evidence validation and standalone reports | Python standard library; optional Codex login or direct OpenAI API key; no imports from `fbn/`, the skill or demo |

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

The existing `/plugin.html` route is now **01 / Summary skill**. Its file/drop reader uses the browser File API; a paste fallback uses the same parser/rendering path. It recognizes task-summary-0/1 and session-summary-1, warns about missing optional groups, and rejects malformed JSON or unsupported/conflicting scope. Imported strings are rendered through text nodes. No file contents enter network requests, URLs, browser storage, the companion database or dashboard totals. A page Content Security Policy blocks connections, embedded images/frames and form submissions. Reset, reload and navigation clear page content, including restored history pages. Files are limited to 64 MB; messages/long text are progressively displayed, tables show up to 500 rows, and very long text is limited to 100,000 displayed characters. The existing enrichment behavior and source adapters are unchanged.

## Data flow and contracts

The companion parses local metadata into `data/local/fbn.sqlite3`, preserving feedback, splits, links, labels and last-good source snapshots. `/api/observatory` projects captured tasks into the dashboard’s separate task-category comparison. The detailed summary path reads the same supported log shapes plus visible conversation content, saving files with independent checkpoints. No summary-file importer exists.

| Format | Scope | Current producer |
|---|---|---|
| `fbn-summary-1` | Companion dataset export | `fbn.companion.engine.redacted_export` |
| `fbn-observatory-1` | Companion dashboard projection | `fbn.companion.dashboard.dashboard_data` |
| `fbn-task-summary-1` | One reviewed task range in one chat | `fbn.summaries.task`, `fbn.summaries.cli` |
| `fbn-session-summary-1` | One session, potentially multiple tasks | `fbn.summaries.batch` |

Task and batch outputs use `.fbn-state.sqlite3` and `.fbn-batch-state.sqlite3`, respectively, under the chosen private output directory. Their identities, file permissions, frozen-task behavior and recovery semantics are preserved through the reorganization. Existing private data is not relocated or migrated.

Detailed task content and its redacted projection share a format name; a future importer must validate field presence, scope and coverage. Whole-session records must not become a single task by assumption. Summary/log overlap needs explicit identity joins before aggregation. These remain functional follow-ups.

### Summary storage

The `text-tools-v1` content policy omits embedded image bytes recursively from tool results and keeps attachment references. It stores identical command-output fields once; `output_aliases` maps omitted field names to the retained field within the same object. Distinct output and standard error remain intact. The policy is included in the batch pipeline identity so older outputs are refreshed when their source logs remain available. Saved-snapshot re-extraction applies the same policy. Original inputs remain untouched; no `prior-revisions/` directory is created.

### Instruction extraction

`fbn/capture/instructions.py` separates real instructions, injected context and mixed records using structured `content_item_kinds` when available, then recognized envelopes. It never excludes a request merely for mentioning plugins or skills. Unknown source kinds and unclosed envelopes remain explicit uncertainty. Fenced and blockquoted examples are retained. The rule version is `rules-v3`, included in the batch pipeline identity so changed rules invalidate unchanged-source skips.

Detailed conversation records retain an `extraction_records` audit, including excluded/unknown decisions. Character ranges and hashes refer to the joined source-message text; byte offsets and record identities refer to the unchanged source log. Mirrored message representations retain their source references. Raw context bodies are not copied into this audit. User-message text contains only the retained instruction portions, and initial descriptions select the earliest nonempty instruction. Attachments alone do not establish a textual objective. The share allowlist continues to omit detailed conversation and extraction provenance.

`fbn/summaries/reextract.py` and `scripts/reextract_sessions.py` support local re-extraction of saved session snapshots when original logs are unavailable. Inputs and checkpoints are unchanged; a separate output directory holds the latest incremented interpretations without copying previous revisions. References point to the previous summary/revision/message key, and capture metadata labels this as saved-message processing, not fresh source capture. Usage resources, configuration, session intervals and explicit feedback are preserved. Relative message/follow-up refs are rebuilt; reviewed intent is joined by stable message key. Old text that was already discarded and absent source metadata cannot be recovered. These re-extracted records are a separate local derivative, not a migration of the original batch checkpoint.

## Packaging and verification

`scripts/build_skill.py` copies the allowlisted capture/summary package hierarchy into `skills/fbn-task-summary/scripts/fbn/`. Generated `fbn_capture/` aliases preserve older Python imports. The source and portable launchers use the same package namespace. The manifest hashes generated runtime files. The archive at `dist/fbn-task-summary.zip` has fixed metadata for repeatable builds and contains only instructions, reference, fictional examples, launchers and selected runtime files.

`--check` compares maintained source, generated runtime, manifest and actual ZIP member names/content, including duplicate/extra members. The archive remains committed at its new location so a clone still carries the distributable artifact. Runtime changes and packaged-guide changes require rebuilding it.

All tests live in importable groups under `tests/`; normal recursive discovery sees every Python test. `python3 scripts/check.py` runs them, dashboard-loader checks, archive/runtime checks, privacy checks and syntax checks for all web JavaScript. `.github/workflows/check.yml` runs the same command on Python 3.9 and 3.12. A local pass is not proof of a completed hosted CI run or a deployment.

## Documentation and remaining work

The root README is the entry point; GOAL_STATE is the current board; this file describes implemented dependencies. `docs/guides/` owns operating instructions; `docs/history/` preserves dated plans and evidence. History paths describe earlier layouts and do not override current guides.

The next functional slice is validated local summary inspection, then reviewed task/dashboard import with duplicate-usage protection. Session segmentation, generative batch accounts, receiving infrastructure, other agent environments, fuller configuration history and attributable task cost remain separate work. A directory move does not establish those features.

The [independent session analytics package](../session-analytics/README.md) implements the [batch analytics design](2026-10-25-batch-session-analytics-design.md) at the top level, outside all existing application packages. It reads summary JSON through a format boundary and produces separate annotations, counts, evidence and a session dashboard projection. It has its own commands, prompts, tests and output storage; it neither imports summary/companion code nor edits demo assets or existing feedback. The conceptual pilot completed two sequential reviews of all 35 baseline sessions in the current Codex conversation. It saves both intermediate stages and identifies the shared-context execution mode; per-stage usage remains unavailable. `validate` and `report` check and regenerate those artifacts without model access. Optional `prepare`/`run` commands support payload previews and automated model execution for later batches. Earlier scoped acceptance, latest-result acceptance, inferred satisfaction, corrections and narrow success reports remain distinct indicators. The new directory is excluded from hosted deployment and is not part of the portable summary bundle. A demo/companion importer is not included.

Within that package, `configuration_activity.py` expands ordered configuration segments into recorded parent work turns and computes 7/30/60-day activity by reported model and reasoning effort. Each turn uses its first retained message timestamp, with tool timestamps as a fallback. Each configuration receives at most one session count per window, including sessions that also use other configurations; row session counts overlap. Source timestamps and configuration mappings have separate coverage. Existing records can read fingerprint-verified source metadata without rerunning the model stages. `report --as-of <timestamp-with-offset> --timezone Asia/Shanghai` fixes the window endpoint; default generation uses the current time. Dedicated configuration JSON/CSV outputs and the pilot's first section expose these counts without changing summary or demo ownership.

## Folder session review

`fbn/companion/batch_review.py` owns local folder loading, validation and review persistence. The companion serves `/api/batch-review/*`; `scripts/review_batch.py` remains a standalone entry point. Both use the browser component in `web/batch-review/`. Saves atomically update `batch-review-result.json` alongside inputs, preserving source summaries. Records retain source identity, revision, content hash, timestamp, `will_use` (boolean), `happy_with_work` (positive/neutral/negative; legacy booleans display as positive/negative), and `worked_score` (1–5). These session ratings are separate from companion task scores and usage totals.

The hosted view uses a browser-only folder adapter: selected files remain in page memory, not network requests or browser storage. Users download review results before closing and reselect the folder with the review file to resume. Only the local view remembers its folder path in session storage and writes files directly. Hosted server routes never read local folders.

## Consolidated dashboard

The dashboard reads the latest local session analytics and its source-matched reviews, and separately reads captured-task enrichment for the category comparison. A configuration is the recorded model and reasoning setting. The aggregate defaults to 50% relative work-turn activity in the chosen rolling window and 50% the reviewed worked-as-intended mean normalized from 1–5 to 0–100. Both inputs must be available; users can change weights and view either input. This descriptive score is not a quality benchmark. Feedback covers selected sessions, while usage covers the chosen time window; mixed-configuration session groups overlap. No community data or work-turn reviews are connected. Fictional examples are explicitly labeled, and old dashboard addresses redirect to the one-page view.
