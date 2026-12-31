# Three-component architecture

## Glossary

- FBN: FLock Benchmark Network. Task: one objective. Session: one conversation potentially containing several tasks.
- OpenCode Desktop: an agent app that exports sessions. OpenCode Go: the service that runs FBN’s evaluator for those exports.
- DSH: DeepSeek Harness Desktop, the application providing native session commands and observations.
- Antigravity CLI is Google’s command-line client, named `agy`. It runs independent evaluations through the signed-in Google AI plan and pins `gemini-4-hydrogen-medium`.
- Antigravity App is Google's desktop agent application. Its native questionnaire presents several questions as pages within one submitted form.
- CLI: command-line interface, used to invoke a program through a terminal.
- pi: a coding-agent harness that saves each conversation as a JSONL session tree. Extension: a pi plug-in that adds a command.
- Configuration: reported model and reasoning setting. Reviewed feedback: explicit human answers, distinct from automatic interpretation.
- API: the interface between browser and server. Projection: a bounded view of saved data prepared for a screen.
- JSON / JSONL / SQLite: structured text records / one record per line / the local database format.
- An upload fingerprint identifies the exact content and revision of a restricted submission.
- Source hash: a content fingerprint. Snapshot: a fixed input copy used by one analysis run.
- Adapter: code translating a particular source or hosting environment into the application's format.
- Portable bundle: a generated ZIP archive containing summary instructions and executable dependencies.
- Invocation controller: the in-memory owner of one source-bound run, feedback request and publication boundary. Runtime binding: the host-supplied receiving session and invocation identity.
- Protocol: versioned process messages, separate from saved-report schemas. MCP: Model Context Protocol, used by local host tools and native structured feedback forms.
- TypeScript: typed JavaScript used for host entry points. Node.js: the runtime executing those entries with type stripping, without a separate build.
- Plugin: this repository as installed by an agent's own plugin manager. OAuth / PKCE: the standard for approving access in a browser / its proof that the program finishing a login is the one that started it. Loopback: the local-only address `127.0.0.1`.
- Upload service: the FBN service storing restricted submissions sent with a personal API key. Upload mode: `ask`, `auto` or `never`. Upload ledger: the local list of confirmed record revisions.


## Unified session analysis

`fbn/session_analysis/` owns the canonical workflow. `capture/` reads source records; `summary/` preserves legacy capture/checkpoint behaviour; `analysis/` validates evidence and reduces outcomes; `transports/` executes model stages. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` retain existing private storage responsibilities. The old forwarding packages have been removed; all callers import these maintained modules directly. The detailed legacy workflow below remains available for maintenance.

The canonical path holds detailed inputs, narrative, evidence and assessment in memory. It resolves `skill/models.json` once and uses the same pinned evaluator for both requests. Codex uses `gpt-6-luna` with medium reasoning. OpenCode Desktop exports use OpenCode Go with `deepseek-v4.1-flash` and high reasoning. Antigravity pins `--model gemini-4-hydrogen-medium` for both stages through the signed-in Antigravity CLI. pi session files use the same Codex evaluator as Codex sessions, so their results stay comparable. Unsupported profiles, identity mismatches and unavailable runtimes fail without fallback. No-save applies to application-managed content; Codex is launched directly with ephemeral sessions and disabled history, without an added operating-system write block. Codex-managed runtime files are outside this guarantee. Work-model usage and evaluator usage remain separate. The local API at `/api/session-analysis/` invokes the same workflow; job state and detailed working data remain in memory; validated restricted results save to the chosen local folder.

A restricted `fbn-session-submission-1` record contains only allowlisted labels, numbers, Shanghai calendar dates for the observed work interval, and optional structured feedback. It excludes conversation, free-text narrative, quotes, source identities, paths, hashes and exact timestamps. It is also the only record the optional upload client sends; the service revalidates it (see [Upload boundary](#upload-boundary)). Restricted submissions save by default under `data/local/task-summary-YYYY-MM-DD/` with a sanitized session label and random suffix. The date uses Asia/Shanghai; `--session-name` overrides the source-filename label and `--no-save-submission` disables saving. Detailed content requires an independently requested owner-only `fbn-private-session-archive-1` archive. Existing source files, reviews and databases are never migrated.


## Components and dependencies

Codex's default local skill starts `skill/scripts/fbn_codex_session.py`, which loads `codex_skill.py`. `codex_context.py` resolves the shell's current-chat identity against one exact transcript and freezes the prefix before its active invocation turn. A reader revalidates that same header, boundary and prefix before publication. The helper shares `LiveSessionInput`, `InvocationController` and the independent evaluator with native integrations, while feedback travels through the invoking agent and the process's standard input. No server registration or hook is involved. This shell-context binding is distinct from the optional native adapter's independently verified tool-call metadata.

Current-session integrations use `live_input.py` and `invocation.py` before entering the existing `run_session_analysis` function. `LiveSessionInput` has a source reader and adapter identity; each read validates the same host session and frozen boundary. The workflow's pre-publication read detects changes to eligible work. Later appends outside that boundary do not change it. Adapter identity joins Python implementation identity for optional private-archive reuse, without changing the saved submission schema.

`InvocationController` scopes duplicate-run protection to a receiving conversation, generates opaque run/request identifiers, validates typed feedback, withholds automatic outcomes until human feedback and coordinates cancellation with atomic publication. Cancellation before commit prevents a new submission; a committed result remains authoritative if cancellation races delivery. No detailed state or active-run journal is added to the library.

`runner_protocol.py` is an opt-in process-stream bridge. It exchanges versioned start/progress/feedback/verification/terminal messages while private native snapshots travel only toward the runner. DSH's host adapter uses `verify_required` to reobserve the same command boundary immediately before publication. Existing CLI JSON and Pi's launcher exchange retain their defaults. Rechecking fixed exported bytes alone establishes snapshot integrity; adapters that can requery their host do so to establish prefix freshness.

Public executable TypeScript entry points are `.codex/extensions/fbn-session-analysis.ts` and `.dsh/extensions/fbn-session-analysis.ts`, matching Pi's protected `.pi/extensions/fbn-session-analysis.ts`. The optional Codex MCP entry uses the small shared `scripts/harness/python-mcp.ts` launcher to start its existing Python tool backend and forward process streams without rewriting source identity or feedback. The launcher owns backend shutdown and verifies owned process identities when forced cleanup must reach separately grouped evaluators. It stores no active-run files. If process inspection is denied, cooperative cleanup and backend-group termination remain available; the launcher reports that detached-process fallback could not be verified.

OpenCode Desktop uses a pure local skill (`.opencode/skills/fbn-session-analysis-opencode/SKILL.md`) with no MCP server or plugin registration. Its launcher (`fbn/session_analysis/skill/scripts/fbn_opencode_session.py`, delegating to `opencode_skill.py` and `opencode_forms.py`) reads OpenCode's host-injected `OPENCODE_SESSION_ID` shell environment variable, exports the current session from the running loopback service, runs `InvocationController` with `OpenCodeGoExecutor`, opens the native session-owned grouped feedback form directly, and re-verifies the frozen prefix before publication.

The native DSH TypeScript extension owns commands, observations, grouped questions and child cleanup. The optional `codex_adapter.py` owns hook-only session bindings and validates them against independent host tool metadata; an unavailable/untrusted hook stops that route. These adapters call the common engine and the same pinned evaluator transports, rather than implementing semantic stages themselves. The obsolete DSH `.mjs` entry and OpenCode MCP server were removed; Codex's optional hook/registration resources live under `.codex/` and its controlled test helpers remain under `integrations/codex/`.

| Owner | Responsibilities | Dependencies |
|---|---|---|
| `fbn/session_analysis/capture/` | Read supported Codex logs, OpenCode Desktop exports (`opencode.py`) and pi session files (`pi.py`); extract conversation and source metadata, classify injected/control dialogue | Standard library |
| `fbn/session_analysis/capture/claude_code.py`, `claude/` | Read one Claude Code session log; Claude's own assessment of its session, checked by the helper `analyze.py` | Capture and the shared contracts, validation and output policy |
| `.claude-plugin/`, `.codex-plugin/`, `.agents/plugins/`, `package.json` | Plugin manifests for Claude Code, Codex and pi, pointing at the maintained skills and extension | None |
| `.pi/extensions/fbn-session-analysis.ts` | pi command for the current conversation: supplies pi's own session file and a cutoff, asks the three feedback questions and starts the in-session command | pi extension API; the session-analysis launcher |
| `fbn/session_analysis/summary/` | Task/session records, commands, checkpoints, library selection, review persistence | Capture and shared feedback validation |
| `fbn/session_analysis/analysis/` pipeline modules | Normalise saved session JSON, extract evidence, assess it, validate references, reduce indicators and write reports | Standard library; optional chosen model transport |
| `fbn/session_analysis/service.py` | Validate requests, freeze selected inputs, start jobs, expose run progress/artifacts | Pipeline, summary library, run state and results reader |
| `fbn/session_analysis/upload_config.py`, `upload.py`, `login.py`, `upload_cli.py` | Upload settings, key, ledger and service client; the post-save decision state machine; browser login; the `python3 -m fbn upload` and `login` commands | Standard library; submission validator and output-policy default folder |
| `fbn/session_analysis/run_state.py` | Persist attempts and successful-source hashes; report freshness | Library's source inventory and review digest |
| `fbn/session_analysis/results.py` | Validate saved run/record identities, match saved reviews, build bounded results and invalidate caches | Saved artifacts and library inventory |
| `fbn/dashboard/` | Prepare dashboard task data; retain separately captured task metadata and its existing feedback operations | Shared validation and source metadata parser |
| `fbn/app/` | Assemble services, enforce local access, dispatch browser requests, map public assets | The three components |
| `web/` | Render the three screens with shared navigation and source context | Local API or fictional hosted adapter |

All maintained Python lives in the `fbn` package. Analytics no longer changes Python's module search path to load a sibling package. Pipeline modules do not import summary-generation or dashboard code; the application service coordinates them through saved records and the library. Summary commands load before server modules, retaining standalone use.

The local Task Analytics page and the dashboard read validated restricted submissions through the same read-only interface. It scans the default folder saved in Task Summary settings and its subfolders. With no configured folder, it uses `task-summary-2026-11-05`. Task Analytics displays the analysis stored in each file. The dashboard compares the batch by automatic classification and reported model and reasoning settings. Older saved analytics are available as a separate dashboard source. The captured-task interfaces in `fbn/dashboard/captured_tasks.py` and `projection.py` remain available to existing callers.

## Antigravity integration

`capture/antigravity.py` reads explicitly selected App `transcript.jsonl` files and the frozen prefix supplied by the live adapter. It validates the recorded step order and completion boundaries, retains visible dialogue and supported tool counts, and excludes hidden reasoning, tool arguments, injected content and FBN control turns. Missing measurements remain unknown. The source is recorded as `antigravity`, separately from `gemini-cli`. Both evaluation stages pin `--model gemini-4-hydrogen-medium` for Gemini 4 Hydrogen with medium reasoning through the signed-in Antigravity CLI. App and batch runs use the signed-in Google AI plan through `agy`, found on `PATH` or at `~/.local/bin/agy`. An absolute `FBN_AGY_EXECUTABLE` overrides discovery. Even previews send eligible dialogue through the signed-in client. The CLI can create its own history even for previews. FBN attempts to clean up only its newly created evaluator sessions through `agy conversations clean`. In testing, the CLI retained local transcripts after cleanup. OpenCode Go does not list Hydrogen in its catalog, so Antigravity uses a separate evaluator profile and transport.

`antigravity_context.py` consumes the parent shell's `ANTIGRAVITY_CONVERSATION_ID`, `ANTIGRAVITY_APP_DATA_DIR` and `ANTIGRAVITY_SOURCE_METADATA`. It requires matching conversation, root and tool identity and resolves the canonical App transcript without accepting a model-selected source path. The recorded launcher call establishes the invocation boundary. Inspect freezes the earlier work and returns a checkpoint and the shared three questions without calling an evaluator. Run requires the same checkpoint, destination and source identity. It matches the exact native `ask_question` request and adjacent completed host result before accepting feedback.

`antigravity_skill.py` passes this live reader and the submitted answers to `InvocationController`. It checks destination access before evaluation, rechecks the source before publication, blocks replay across shell processes with an expiring empty marker in the operating system's temporary directory, and calls the existing upload workflow after saving. Detailed dialogue and model drafts remain in memory unless a private archive is explicitly requested through the batch workflow. Default report names use `antigravity` and a random suffix.

The host alias is maintained under `integrations/antigravity/skills/`. `install_antigravity.py` creates a new workspace or global skill directory with absolute launcher paths and preserves existing installations. The portable build includes the alias template as `references/antigravity.md`, alongside one canonical `SKILL.md`. It installs no hook or MCP server. The adapter targets the observed App 2.39.0 metadata and questionnaire result format and fails closed when these contracts are unavailable. Verification categories and current limits are recorded in [the dated evidence](history/2026-12-12-antigravity-verification.md).

## Upload boundary

Uploading is an application-layer step after publication. `capture/`, `analysis/`, `transports/`, `workflow.py` and the dashboard never import the upload modules, and the restricted submission schema is unchanged. Only a saved record that passes `validate_submission` can be sent, as one multipart file to the service's `/api/v1/submissions`; the service revalidates it and deduplicates by owner, record identifier and revision. Previews, private archives, legacy records, review sidecars and the hosted build never reach the client.

`upload_config.py` owns settings in the user configuration folder (`~/.config/fbn`, or `FBN_CONFIG_DIR`), outside the repository and `data/local/`: the mode and any service address override, an owner-only key file and the upload ledger. The ledger keeps the latest attempt and the highest confirmed revision for each record identifier separately, so a failed newer attempt never hides an earlier confirmation. It is central rather than beside each summary because summary folders are scanned by Task Analytics and the dashboard. The service address defaults to `DEFAULT_BASE_URL` (`https://benchmark.flock.io`). Only an override is stored, so changing the default in a later release reaches everyone who has not overridden it. The key is accepted from browser login, from `upload setup`, which requires a terminal and reads the key with hidden input, or from `FBN_API_KEY`; an address override only from `upload setup` and `FBN_BASE_URL`. Skill instructions let an agent change the mode only by relaying the person's answer to a mode question. `upload.py` sends with the standard library, refuses redirects so the key stays with the service, retries only network errors, server errors and bounded rate limits, and returns fixed status codes without echoing service messages.

`login.py` follows OAuth for native apps (RFC 8252, with PKCE, RFC 7636). It listens once on a random port of `127.0.0.1`, opens the service's `/connect` page with that port, a random state and the hash of a random verifier, and accepts only `GET /callback` with that state and its own host name. The page passes a one-time code, never the key, and `POST /api/v1/connect` returns the key only to the holder of the verifier. The command has no option for another service address, so an agent that runs it can't send the person elsewhere, and nothing is stored unless the person approves on the page. Its output holds fixed status codes, never the key or its prefix.

`after_save` turns a finished result into an upload block: `not_saved`, `off`, a question (`setup_required` with the mode question, `awaiting_decision` with the share question) or a send outcome. `apply_decision` applies one answer and returns the next block. `InvocationController.run` accepts an optional `upload_handler`, called once after a complete result and before the terminal event; an exception there becomes `upload_failed` without changing the saved submission. Hosts that render forms in process (the Codex MCP adapter and the OpenCode helper) resolve questions with `resolve_interactively`. pi and DSH's native extension ask in TypeScript and run the `decide` command. The Antigravity and Codex local skills, DSH's compatibility skill and Claude Code receive the question in the result and ask through the host's choice tool. Batch mode passes `explicit=True` only for `--upload`, and never asks.

Pending upload questions and in-session recovery carry the original submission fingerprint outside the saved file. The host passes it unchanged to `decide` for a question or `retry` for a previously approved report. Both commands validate one snapshot and check the complete report before updating settings, recording history or sending that same object. A mismatch returns `submission_changed`. Setup requires an unset mode, a share answer requires `ask`, and recovery requires `ask` or `auto`. A stale question returns `upload_mode_changed`. Preference writes share a short file lock, so the first-use check and write cannot overwrite a concurrent setting. No lock is held during a network request. Standalone `send` remains an explicit request for the current file.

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

The repository root is itself the plugin for Claude Code, Codex and pi, so an installed copy is a clone with the same layout, and the launchers find the runtime as they do in a checkout. `default_submission_directory` recognises such a copy by its path and saves in the user configuration folder instead, because updating the plugin replaces the copy, ignored files included.

The skill's only maintained source is `fbn/session_analysis/skill/`. `scripts/build_skill.py` assembles its instructions, examples and selected maintained Python modules in memory. It writes a reproducible archive under ignored `output/build/`; executable copies and checksum manifests exist inside the generated archive only. Extracted bundles run independently of this checkout.

Old wrapper directories, duplicated executable trees, committed archives and unreachable concept implementations are removed. Git commit `03a3214` preserves the previous source. Dated documents in `docs/history/` explain earlier decisions and do not override this architecture.
