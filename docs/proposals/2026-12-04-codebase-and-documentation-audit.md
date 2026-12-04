# FBN-demo Codebase and Documentation Audit

Date: 2026-12-04

Branch audited: `harness-common-implementation-codex-opencode-dsh` (based on `main` at `8dccb3a`, including uncommitted common-harness and TypeScript entry-point changes)

## Glossary

- **FBN**: FLock Benchmark Network.
- **Canonical workflow**: The in-memory session-analysis pipeline (`fbn/session_analysis/workflow.py`) that captures a session, runs two pinned evaluator stages, collects optional 3-question human feedback, and writes a restricted `fbn-session-submission-1` JSON record.
- **Legacy analytics pipeline**: The earlier disk-backed workflow (`fbn/session_analysis/summary/`, `library.py`, `service.py:SessionAnalyticsService`, `analysis/pipeline.py`) that copies full `fbn-session-summary-1` files into `data/local/task-summary-library/` and writes reports under `data/local/session-analytics/`.
- **Captured-task plane**: The SQLite-backed companion (`fbn/dashboard/captured_tasks.py`, `data/local/fbn.sqlite3`) that imports local Codex logs and CodexBar usage with an 8-field task-level feedback schema.
- **Harness / host adapter**: Integration code binding FBN to a conversation host (`codex`, `opencode`, `dsh`, `pi`, or `claude`).
- **Restricted submission**: The allowlisted `fbn-session-submission-1` JSON record excluding transcripts, free-text narratives, quotes, source paths, and exact timestamps.
- **Portable bundle**: A generated ZIP archive (`output/build/fbn-session-analysis.zip` or `output/build/fbn-session-analysis-chat.zip`) intended to run outside the repository checkout.

---

## 1. Overall Project Description

`FBN-demo` is a **zero-third-party-dependency local benchmark and session-evaluation application** for AI coding and agent harnesses. It captures completed work from agent conversations, interprets evidence with a pinned evaluator model, pairs automatic assessments with explicit human review answers, and compares model/reasoning configurations in a local browser companion.

### Core Architecture & Components

The repository is built on **Python 3.9+ standard library** (no PyPI packages in `requirements.txt`), **vanilla HTML/CSS/JavaScript** (no frontend bundler), and **Node.js 22.23+** (used for browser tests and built-in `--experimental-strip-types` execution of TypeScript host entry points).

| Area | Primary Source | Role |
|---|---|---|
| **01 Task Summary** | `fbn/session_analysis/review.py`, `library.py`, `summary/`, `web/task-summary/` | Load local summary folders or single files, record human feedback (reuse, satisfaction, worked score 1–5), and manage legacy analytics availability. |
| **02 Task Analytics** | `fbn/session_analysis/analysis/`, `service.py`, `results.py`, `run_state.py`, `web/task-analytics/` | Inspect embedded analysis in restricted submissions, or run/inspect the legacy batch analytics pipeline. |
| **03 Dashboard** | `fbn/dashboard/` (`submissions.py`, `captured_tasks.py`, `projection.py`), `web/dashboard/` | Aggregate and compare usage, outcomes, and human feedback across `(model, reasoning_effort)` configurations. |
| **Canonical Session Analysis Engine** | `fbn/session_analysis/` (`workflow.py`, `input.py`, `submission.py`, `config.py`, `output_policy.py`, `capture/`, `transports/`) | In-memory two-stage evaluation (narrative+evidence extraction, then assessment reduction) producing allowlisted `fbn-session-submission-1` JSON files. |
| **Multi-Harness Integrations** | `.codex/`, `.opencode/`, `.dsh/`, `.pi/`, `claude/`, `scripts/harness/python-mcp.ts`, `fbn/session_analysis/*_{adapter,skill,mcp,forms,context}.py` | Bind FBN to live conversations across five harnesses: **Codex** (local skill + optional MCP/hook), **OpenCode Desktop** (MCP + session-owned HTTP forms), **DSH** (native TS extension + Bash compatibility skill), **Pi** (native TS extension), and **Claude** (self-evaluating skill for Claude chat, Cowork, and Claude Code). |
| **App Server & Hosting** | `fbn/app/server.py`, `fbn/app/assets.py`, `api/demo.py`, `scripts/build_hosted.py`, `scripts/export_snapshot.py`, `scripts/stage_snapshot.py` | Loopback-only HTTP server (`127.0.0.1:8775`), fictional Vercel demo builder (`public/`), and read-only protected snapshot exporter. |

### Repository Scale & Verification Baseline

- **Maintained non-test Python**: 86 files (~15,000+ lines across `fbn/`, `scripts/`, `integrations/`, `claude/`, `api/`), including ~12,965 lines in `fbn/` alone.
- **Web & TypeScript sources**: 26 files under `web/` (2,667 lines) and 5 TypeScript files across `.codex/`, `.opencode/`, `.dsh/`, `.pi/`, and `scripts/harness/` (736 lines).
- **Automated test suite**: 79 files (~12,962 lines) covering 513 Python unit/integration tests and 105 Node.js browser/TypeScript tests, plus bundle-reproducibility and repository-privacy checks (`scripts/check.py`).
  - During this audit, non-HTTP Python tests (487/487), bundle checks (`build_skill.py --check`, `claude/build_skill.py --check`), privacy scan (258 files, 0 findings), and 104/105 Node.js tests passed under sandboxed execution (the remaining 26 Python HTTP tests and 1 Node `ps`-inspection test require loopback sockets or process inspection outside the sandbox).

---

## 2. Code Quality, Redundancy, and Structural Complexity Audit

### What Is Working Well

1. **Strict privacy and allowlist discipline**: `fbn/session_analysis/submission.py` builds restricted submissions by explicit allowlist rather than redaction, rejects secret-like token prefixes, strips raw transcripts/timestamps, and isolates `workflow.py` error codes from private payloads.
2. **Strong concurrency and atomic-publication invariants**: `invocation.py` (`InvocationController`) enforces per-conversation duplicate-run guards, commit-vs-cancel locking, and pre-publication source freshness verification; `output_policy.py` writes files atomically with `0o600` permissions and symlink protection.
3. **Zero external runtime dependencies**: Running on pure Python stdlib and Node.js built-ins keeps portable ZIP bundles self-contained and easy to audit.
4. **High test coverage**: Nearly 1:1 test-to-source line ratio (~12.9k lines of tests for ~13.0k lines in `fbn/`), including negative tests for privacy, stale revisions, symlink traversal, and protocol ordering.

---

### Structural Complexity Issues

#### 2.1 Four Coexisting Pipelines & Confusing Legacy Naming
The repository has evolved through multiple architectural iterations without retiring earlier data planes or consolidating names:
1. **Canonical in-memory workflow** (`workflow.py`, `SessionAnalysisService`, `/api/session-analysis/*`, `fbn-session-submission-1`).
2. **Legacy disk-backed library & analytics** (`summary/`, `library.py`, `SessionAnalyticsService`, `/api/session-analytics/*`, `fbn-session-summary-1`).
3. **Legacy captured-task SQLite companion** (`fbn/dashboard/captured_tasks.py`, `fbn.sqlite3`, `/api/data`, `/api/observatory`, `fbn/shared/feedback.py`).
4. **Standalone Claude in-context skill** (`claude/fbn-session-analysis-chat/scripts/analyze.py`).

This layering creates significant cognitive overhead:
- **Route/component naming drift**: The three UI screens are named *Task Summary*, *Task Analytics*, and *Dashboard* in `web/`, but their URLs remain `/batch-review/index.html`, `/`, and `/observatory/index.html`.
- **Near-identical API prefixes**: `fbn/app/server.py` simultaneously exposes `/api/session-analysis/*` (canonical workflow) and `/api/session-analytics/*` (legacy analytics — plus two aliases `/api/task-analytics/*` and `/api/analytics/*`), alongside three aliases for the library (`/api/task-library`, `/api/task-summary-library`, `/api/summaries`).

#### 2.2 Flat Module Sprawl in `fbn/session_analysis/` & Portable Bundle Bloat
`fbn/session_analysis/` currently holds **24 flat Python modules** directly at its root plus 5 subpackages (`capture/`, `summary/`, `analysis/`, `transports/`, `skill/`). It mixes three unrelated concerns in one namespace:
- **Core engine** (`workflow.py`, `input.py`, `submission.py`, `config.py`, `narrative.py`, `output_policy.py`, `cli.py`)
- **Host adapters & protocols** (11 files: `invocation.py`, `live_input.py`, `mcp_peer.py`, `runner_protocol.py`, `codex_adapter.py`, `codex_context.py`, `codex_skill.py`, `dsh_adapter.py`, `dsh_skill.py`, `opencode_forms.py`, `opencode_mcp.py`)
- **Local web-server persistence & services** (5 files: `library.py`, `service.py`, `review.py`, `results.py`, `run_state.py`)

This causes **three concrete technical penalties**:
1. **Portable bundle bloat (35.6%–39.2%+)**: `scripts/build_skill.py` (lines 31–37) packages *every* `.py` file under `fbn/session_analysis/` plus `fbn/__main__.py` (which imports `fbn.dashboard` and `fbn.app` — neither of which is in the bundle). As a result:
   - `fbn-session-analysis.zip` (88 files, 756,770 bytes) ships **17 web/legacy-only files (269,278 bytes, 35.6%)** including `library.py`, `service.py`, `review.py`, `results.py`, `run_state.py`, `summary/`, `analysis/pipeline.py`, `analysis/report.py`, `transports/codex.py`, and `transports/openai.py`.
   - `fbn-session-analysis-chat.zip` (70 files, 687,504 bytes) copies the entire `scripts/fbn/` tree from `build_skill.py`, shipping **39.2%** web/legacy files plus all unused Codex/OpenCode/DSH/Pi capture, transport, and MCP adapters even though `claude/.../analyze.py` only imports 8 core modules.
2. **Over-broad `implementation_identity()` hashing**: `fbn/session_analysis/workflow.py:54–59` hashes *every* `.py`, `.md`, and `.json` file recursively under `fbn/session_analysis/` **twice per run** (at start and before publication). Editing a web UI reviewer route in `review.py`, a library helper in `library.py`, or an example file in `skill/examples/` invalidates archive reuse and triggers `execution_settings_changed` during an active run.
3. **Layer-boundary inversions**:
   - `fbn/session_analysis/input.py:13,17` (canonical workflow) imports `session_summary` from `summary/batch.py` and `automatic_controls`/`time_iso` from `summary/task.py`, preventing `summary/` from being isolated as legacy-only.
   - `fbn/session_analysis/capture/dsh_local.py` imports `fbn.session_analysis.input` (a layer inversion: `docs/architecture.md:46` states `capture/` depends only on the standard library).
   - `fbn/session_analysis/service.py` directly calls private methods on collaborators (`self.library._write()` on line 86; `self.results._library_snapshot()` on line 134).
   - `integrations/codex/probe_metadata.py:18` imports six private `_`-prefixed symbols from `codex_adapter.py` (`_Binding`, `_feedback_answers`, `_feedback_schema`, `_metadata`, `_tool_result`).

#### 2.3 Monolithic Files & High-Complexity Functions
Several modules have grown into large multi-responsibility files with high branching density:

| File / Symbol | Size / Complexity | Issue |
|---|---|---|
| `fbn/app/server.py:make_server()` | 318 lines / 133 branches | Entire HTTP router (`do_GET` 99 lines / 45 branches; `write_route` 110 lines / 50 branches), CSRF checks, upload sizing, and 35+ routes defined as closures inside one function. |
| `web/task-summary/review.js` | 913 lines | Combines a 20,321-character single-line inline JSON Schema copy, a custom schema validator, legacy folder review, restricted submission review, single-file mode, library availability, and settings management. |
| `fbn/session_analysis/library.py` | 694 lines | Handles file ingestion, symlink safety, review-source registry, user-review persistence, availability toggles, snapshot copying, and settings. Also re-reads and JSON-parses every file in `sessions/` repeatedly (e.g., `remove()` calls `self.list()` up to 3 times on lines 578, 581, 588). |
| `fbn/session_analysis/service.py` | 523 lines | Houses two distinct service classes (`SessionAnalyticsService` and `SessionAnalysisService`) with duplicated path-containment helpers (`_under` / `_path` vs `_selected_path`) and hardcoded model defaults. |
| `fbn/session_analysis/workflow.py:run_session_analysis()` | 194 lines / 61 branches | Orchestrates validation, capture, archive resume, executor creation, retry loop, both stages, feedback, freshness recheck, publication, and partial-archive fallback in one function. |
| `fbn/session_analysis/analysis/reduce.py:reduce_assessment()` | 161 lines / 58 branches | Dense nested validation and signal-reduction logic. |
| `.dsh/extensions/fbn-session-analysis.ts` | 359 lines | Re-implements NDJSON framing, protocol state-machine checks, option parsing, feedback choice maps, and process-group teardown directly inside the extension. |

---

### Concrete Redundancies & Duplication

1. **Duplicate Codex transports (`transports/codex.py` vs `transports/memory_codex.py`)**:
   - Both implement `codex_executable()` with identical hardcoded macOS `.app` paths, define separate `ModelError` classes, construct `codex exec --ignore-user-config ... --disable ... --json` CLI flags, and parse the same JSONL `item.completed` / `turn.completed` events.
   - Because they are maintained separately, they have already drifted: `codex.py:55–57` disables 15 features while `memory_codex.py:20–25` disables 20 features (`multi_agent_v2`, `chronicle`, `context_management`, `daemon_auto_start`, `unbounded_connection_retries`) and adds `--ignore-rules` and `history.persistence="none"`.
2. **Duplicated 3-question feedback schema, labels, and validation (7+ copies)**:
   - `fbn/shared/feedback.py` only validates the legacy 8-field captured-task schema (1–10 experience score), NOT the 3-question session review schema.
   - Meanwhile, `(will_use, happy_with_work, worked_score)` rules and UI choice labels (`Yes/No/Skip`, `Positive/Neutral/Negative/Skip`, `1..5/Skip`) are re-defined across `submission.py`, `workflow.py:23–28 & 148–158`, `library.py:289–297`, `review.py:20 & 141–146`, `codex_adapter.py:134–164`, `codex_skill.py:24 & 32–46`, `dsh_skill.py:43–52`, `invocation.py:37–46`, `.dsh/extensions/fbn-session-analysis.ts:54–58`, and `.pi/extensions/fbn-session-analysis.ts:31–41`.
3. **20 KB duplicated JSON Schema in frontend JS**:
   - `web/task-summary/review.js:3` embeds a 20,321-character single-line copy of `SUBMISSION_SCHEMA` (plus a 55-line JS validator) even though `fbn/app/server.py:133–135` already serves `GET /api/session-analysis/schema`. Any schema change in Python requires manual synchronization into that single JS line.
4. **Duplicate save-option parsing & preflight write checks across adapters**:
   - `no_save` + `output_directory` validation and `OutputPolicy` construction are repeated nearly verbatim in `codex_adapter.py:205–225`, `codex_skill.py:114–132`, `dsh_adapter.py:62–74`, `dsh_skill.py:55–61`, and `opencode_mcp.py:87–103`.
   - `dsh_skill.py:64–81` (`_check_output_directory`) duplicates `invocation.py:63–84` (`preflight_output`), and omits the `and directory != directory.parent` safety guard on line 71.
5. **Duplicate MCP controller lifecycle tracking**:
   - `CodexSessionTool` (`codex_adapter.py:173–263`) and `OpenCodeSessionTool` (`opencode_mcp.py:184–231`) repeat identical `_controllers`, `_cancelled` (capped at 100), `cancel(request_id)`, and `close()` state management.
6. **Four separate atomic file-write implementations**:
   - `output_policy.py:atomic_write_json`, `library.py:_write`, `review.py:153–162`, and `summary/state.py:atomic_write`.
7. **Duplicate route/asset handling**:
   - `fbn/app/server.py:185–190` special-cases `/batch-review/*` with a hardcoded 6-file allowlist that duplicates `fbn/app/assets.py:26–27`.
   - `fbn/app/assets.py:20–23` maps both `/dashboard/dashboard.{js,css}` and `/observatory/assets/consolidated.{js,css}` to the same files, causing `build_hosted.py` to emit duplicate assets.
8. **Duplicate Claude `SKILL.md` files**:
   - `claude/SKILL.md` (39 lines) and `claude/fbn-session-analysis-chat/SKILL.md` (37 lines) are ~95% identical copies differing only in relative reference paths and one line about `SKILL_DIR`.

---

### Dead Code, Hardcoded Assumptions, and Maintainability Traps

| Finding | Location | Details |
|---|---|---|
| **Dead HTML text replacement** | `scripts/build_hosted.py:123` | Replaces `"local personal evidence and a fictional community preview"` — a string that appears **0 times** anywhere in `web/`. |
| **Unused constant** | `fbn/session_analysis/service.py:19` | `DEFAULT_INPUT = ROOT / "data/local/batch-summary-baseline-20261025"` is never referenced anywhere. |
| **Superseded MCP dispatcher** | `fbn/session_analysis/opencode_mcp.py:139–181` | `dispatch()`, `_error()`, `_tool_result()`, and `PROTOCOLS` are bypassed by `main()` (which uses `McpPeer`), remaining only for older tests. |
| **Locally unused helper** | `fbn/session_analysis/codex_adapter.py:266` | `_tool_result()` is unused in `codex_adapter.py` and exists only because `integrations/codex/probe_metadata.py` imports it. |
| **Redundant collision check** | `fbn/session_analysis/workflow.py:220–224` | Line 220 checks `_same_file(policy.submission_path, policy.private_archive_path)`, which is immediately re-checked by lines 222–224 over `destinations`. |
| **No-op `await`** | `.codex/extensions/fbn-session-analysis.ts:8` | `await runPythonMcp(...)` awaits a `void` function (while `.opencode/extensions/fbn-session-analysis.ts:7` does not). |
| **Empty leftover directory** | `.dsh/plugins/fbn-session-analysis/` | Empty directory left behind after migrating from `.mjs` plugin to `.dsh/extensions/fbn-session-analysis.ts`. |
| **Hardcoded November 5 date** | `review.py:17`, `dashboard/submissions.py:12`, `scripts/build_hosted.py:35` | `"task-summary-2026-11-05"` is hardcoded as the fallback folder across three modules and snapshot validation. |
| **Hardcoded evaluator profile outside `models.json`** | `service.py:155,184,416`; `web/task-analytics/session-analysis.js:26` | Hardcodes `"gpt-6-luna"`, `"medium"`, and `"codex"`. In `session-analysis.js:26`, changing `models.json` silently hides the entire UI panel; `SessionAnalysisService.start()` also ignores non-Codex `source_harness` values. |
| **Checked-in minified web source** | `web/dashboard/index.html` (1 line), `web/task-analytics/task-analytics.css` (1 line), `web/dashboard/dashboard.css` (2 lines), `web/shared/style.css` (9 lines) | Hand-maintained source files are stored minified on single multi-kilobyte lines, hurting diff readability and reviewability. |
| **Privacy scanner gap** | `scripts/check_repository_privacy.py:68–77` | Scans `output/build/fbn-task-summary.zip` (obsolete name) instead of `fbn-session-analysis-chat.zip`, and omits `claude/` from untracked `source_paths`. |
| **Unflagged Pi vs. common-harness UX divergence** | `.pi/extensions/fbn-session-analysis.ts:134–137` | Displays automatic outcome verdicts (`Acceptance`, `Satisfaction`, `Success`) in the Pi widget *before* human feedback, whereas Codex/OpenCode/DSH withhold verdicts via `neutral_preview()`. |

---

## 3. README and Documentation Audit

We reviewed `README.md` alongside `docs/usage.md`, `docs/architecture.md`, `docs/development.md`, `AGENTS.md`, `.codex/README.md`, `integrations/codex/README.md`, `fbn/session_analysis/skill/SKILL.md`, `.dsh/skills/.../SKILL.md`, `.opencode/skills/.../SKILL.md`, and `claude/SKILL.md`.

### 3.1 Readability & Information Architecture

1. **Inverted opening**: `README.md` opens with a **22-bullet Glossary** (lines 3–25) starting with *"TypeScript: typed JavaScript used by `.ts` host entry points"* — before ever telling the reader what FBN-demo is or why it exists (which doesn't appear until line 29). A newcomer has to read through definitions of "Host adapter", "Invocation controller", and "Runtime binding" without any context.
2. **Append-only specification tone**: Rather than reading as a cohesive onboarding guide, `README.md` reads like accumulated change notes and defensive caveats (*"The existing Pi extension is unchanged"*, *"The obsolete forwarding packages have been removed"*, *"Source folders, saved reviews, identity/revision fields and existing local data formats have not been migrated"*, *"The recorded address does not establish that this revision is deployed"*).
3. **Scattered & fragmented instructions**: Setup, flags, and constraints for a single task are split unpredictably across files:
   - To set up Codex MCP + hooks, a user must cross-reference `README.md`, `docs/usage.md`, `.codex/README.md`, `fbn/session_analysis/skill/SKILL.md`, and `fbn/session_analysis/skill/references/in-session.md`.
   - To understand what *"the November 5 folder"* in `README.md:115` means, the reader must open `docs/usage.md` or `docs/architecture.md` to discover `data/local/task-summary-2026-11-05`.
   - Environment variables (`FBN_OPENCODE_GO_API_KEY`, `FBN_CODEX_EXECUTABLE`, `FBN_PYTHON`, `FBN_SESSION_ANALYSIS_LAUNCHER`) are never summarized in one table; `FBN_CODEX_EXECUTABLE` is not documented in `README.md` at all.

### 3.2 Heavy Cross-Document and Internal Duplication

- **Verbatim 3-paragraph copy-paste**: The exact same *"Unified session analysis"* block (~250 words) is duplicated nearly word-for-word in `docs/architecture.md:21–27`, `docs/usage.md:25–31`, and `docs/development.md:23–29`, and repeated again in prose in `README.md:311–331` and `AGENTS.md:66–70`.
- **Duplicated Glossaries in every file**: Every active guide, README, and skill file begins with an overlapping 10–25 bullet Glossary (driven by the rule in `AGENTS.md:62`). In `docs/development.md`, **`Vercel` is defined twice in the same Glossary** (line 13 and line 16).
- **Copy-pasted installation snippets**: The full Pi JSON, Codex TOML, OpenCode JSON, and DSH patch/symlink blocks are duplicated verbatim between `README.md` and `docs/usage.md` (and `.codex/README.md`).
- **Internal repetition inside `README.md`**:
  - The 4 `.ts` entry points are listed twice (lines 123–128 and line 315).
  - *"TypeScript is typed JavaScript"* is stated twice (line 5 and line 315).
  - The batch CLI invocation appears twice (lines 283 and 322).

### 3.3 Concrete Inconsistencies, Contradictions, and Omissions

| Issue | Exact Location(s) | Impact |
|---|---|---|
| **Unfinished TODO checkbox in `README.md`** | `README.md:319` (`- [ ] Document how to configure and verify an explicit write grant for DSH report folders...`) | Unfinished draft task sitting in the main project README. |
| **Claude skill completely omitted from main docs** | `README.md`, `docs/usage.md`, `docs/architecture.md`, `AGENTS.md` (only appears in `docs/development.md:15,62,97–103`) | Users reading `README.md` or `docs/usage.md` have no idea `claude/` exists, how to install/use it for Claude chat/Cowork/Claude Code, or how it differs (self-evaluation of visible context, no token/timing metadata). |
| **Contradiction on Codex feedback UX** | `README.md:171,272` (*"asks the three feedback questions together in chat"* / *"collects feedback in chat"*) vs. `docs/usage.md:41–43,57` & `SKILL.md:45–47` (*"A plain-text question list or typed-rating fallback does not satisfy the skill contract"*; requires `request_user_input_async`) | Misleads users and reviewers about the actual feedback contract enforced by the skill. |
| **Contradiction on live runtime requirement** | `README.md:331` (*"Live operation requires an installed, authenticated Codex runtime."*) vs. `README.md:132,317` | False for OpenCode and DSH (which use OpenCode Go / `deepseek-v4.1-flash`) and for Claude (which self-evaluates). |
| **Incomplete repository tree in `README.md`** | `README.md:290–305` | Omits 6 top-level directories: `.codex/`, `.dsh/`, `.opencode/`, `.pi/`, `claude/`, and `integrations/`. |
| **Inconsistent batch CLI flags inside `README.md`** | `README.md:283` (`--source-harness codex --session-file ...`, omits `--mode batch`) vs. `README.md:322` (`--mode batch --session-file SESSION_FILE`, omits `--source-harness`) | Confusing to have two conflicting canonical CLI examples 40 lines apart. |
| **OpenCode Desktop version mismatch** | `fbn/session_analysis/skill/SKILL.md:62` (`2.2.6`) vs. `docs/usage.md:75` (`2.3.2`) | Unclear which export/runtime version is supported. |
| **Active README links to dated proposal** | `README.md:313` links to `docs/proposals/2026-12-02-common-harness-implementation-plan.md` | Violates the repo's own rule (`AGENTS.md:21,62`) that active guides should not depend on dated plans/checkpoints. |
| **Unexplained route-vs-directory naming & missing CLI flags** | `README.md:111–115` | Lists `/batch-review/` and `/observatory/` URLs without explaining how they map to `web/task-summary/` and `web/dashboard/`; omits `--days`, `--interval`, `--codex-home`, `--helper`, `import`, `task-summary`, `batch-summary`, and `analytics` quick-references. |

---

## 4. Recommended Improvements

Recommendations are grouped by priority and risk, preserving existing `data/local/` storage compatibility, Pi regression boundaries, and the zero-external-dependency design.

### Priority 0 — Quick Hygiene & Low-Risk Fixes (1–2 hours)

1. **Remove confirmed dead code and stale artifacts**:
   - Delete unused `DEFAULT_INPUT` in `fbn/session_analysis/service.py:19`.
   - Delete dead HTML `.replace(...)` in `scripts/build_hosted.py:123`.
   - Delete empty `.dsh/plugins/fbn-session-analysis/` directory.
   - Remove redundant `_same_file` branch in `fbn/session_analysis/workflow.py:220–221` and no-op `await` in `.codex/extensions/fbn-session-analysis.ts:8`.
   - Remove duplicate `/batch-review/*` serving block in `fbn/app/server.py:185–190` (let `asset_path()` in `fbn/app/assets.py` be the single static-route handler).
2. **Fix small correctness & scanner gaps**:
   - Add `and directory != directory.parent` guard (or delegate directly to `invocation.preflight_output`) in `fbn/session_analysis/dsh_skill.py:71`.
   - Update `scripts/check_repository_privacy.py` to scan `output/build/fbn-session-analysis-chat.zip` (replacing obsolete `fbn-task-summary.zip`) and add `"claude"` to `source_paths`.
   - Make `SessionAnalyticsService.config()` (`service.py:155`), `SessionAnalysisService.config()` (`service.py:416`), and `web/task-analytics/session-analysis.js:26` read profile defaults from `config.resolve_profile()` instead of hardcoding `"gpt-6-luna"` / `"medium"` / `"codex"`.

### Priority 1 — README & Documentation Restructuring (Half Day)

1. **Rewrite `README.md` as a true top-level entry point**:
   - **Lead with value and quickstart**: Start with a 2-sentence overview of FBN-demo, the 3-component diagram, and a 5-line Quick Start (`python3 run.py` + canonical CLI), moving the Glossary to the bottom (or linking to one shared `docs/glossary.md`).
   - **Consolidate harness matrix**: Include **all five harnesses** (Codex, OpenCode, DSH, Pi, and **Claude**) in one comparison table showing entry point, evaluator model/provider, feedback mechanism (noting Pi's pre-feedback preview difference), and install link.
   - **Remove duplication & contradictions**:
     - Keep concise one-liner invocation examples in `README.md`; move all full JSON/TOML install fragments into `docs/usage.md` as the single source of truth.
     - Fix the Codex feedback wording (choice prompt via `request_user_input_async`, not plain-text chat), fix the Codex-only live-runtime claim on line 331, resolve or move the `- [ ]` DSH write-grant TODO into `docs/usage.md`, update the repo tree to include `.codex/`, `.dsh/`, `.opencode/`, `.pi/`, `claude/`, and `integrations/`, and add a single environment-variable reference table.
2. **Deduplicate `docs/` and `claude/` docs**:
   - Replace the copy-pasted 3-paragraph *"Unified session analysis"* preamble in `usage.md`, `architecture.md`, and `development.md` with a 2-line link to `architecture.md`.
   - Deduplicate `docs/development.md`'s double `Vercel` glossary entry and reconcile OpenCode version (`2.2.6` vs `2.3.2`).
   - Collapse `claude/SKILL.md` into a short wrapper pointing to `claude/fbn-session-analysis-chat/SKILL.md` (or generate the bundle copy cleanly from one canonical source) so the two Claude skill documents cannot drift.
   - Replace active `README.md` links to `docs/proposals/` with a concise status section in `docs/usage.md`.

### Priority 2 — Package Reorganization & Clean Boundaries (1–2 Days)

Split the 24 flat modules in `fbn/session_analysis/` into three cohesive subpackages (keeping thin re-export shims only if external callers need a transition window):

```text
fbn/
├── session_analysis/          # Portable core (packaged into skill ZIPs)
│   ├── core/                  # workflow.py, input.py, submission.py, config.py,
│   │                          # narrative.py, output_policy.py, cli.py, feedback_contract.py
│   ├── capture/               # Pure stdlib source readers (decouple dsh_local from input.py)
│   ├── analysis/              # contracts.py, normalize.py, reduce.py, prompts/ (+ legacy report/pipeline moved out)
│   ├── transports/            # Unified Codex transport + opencode_go.py
│   ├── adapters/              # invocation.py, live_input.py, mcp_peer.py, runner_protocol.py,
│   │                          # codex_{adapter,context,skill}.py, opencode_{mcp,forms}.py, dsh_{adapter,skill}.py
│   └── skill/                 # SKILL.md, models.json, references/, scripts/
├── local_companion/           # Web/server-only state (NOT packaged into skill ZIPs)
│   ├── library.py             # SessionLibrary
│   ├── review.py              # Folder reviewer
│   ├── service.py             # Split into analytics_service.py + analysis_service.py
│   ├── results.py             # Latest results reader
│   ├── run_state.py           # Freshness state
│   └── legacy/                # summary/ (task.py, batch.py, state.py, reextract.py) + analysis/{pipeline,report,cli}.py
├── dashboard/                 # submissions.py, captured_tasks.py, projection.py
├── app/                       # server.py (split into route modules) + assets.py
└── shared/                    # atomic_io.py, feedback.py
```

**Concrete payoffs of this split**:
- **Eliminates ~36%–60% of portable ZIP bloat**: `scripts/build_skill.py` packages only `session_analysis/` (core + capture + analysis + transports + adapters), and `claude/build_skill.py` packages only `session_analysis/core/` + `analysis/` contracts/reduce/prompts — omitting `fbn/__main__.py`, `local_companion/`, and unrelated harness adapters.
- **Scopes `implementation_identity()` accurately**: Hashing only `core/`, `capture/`, `analysis/`, and `transports/` means web UI or README edits never invalidate CLI/skill archive reuse or abort active runs.
- **Fixes layer inversions**: Move shared summary-building primitives (`session_summary`, `automatic_controls`, `time_iso`) out of legacy `summary/` into `capture/` or `core/`, and move shared `InputError`/snapshot helpers so `capture/dsh_local.py` does not import upward from `input.py`.

### Priority 3 — Code Deduplication & Modularity (1–2 Days)

1. **Unify feedback contracts**: Create a single `session_feedback.py` module defining `QUESTIONS`, choice labels/mappings (`Yes/No/Skip`, etc.), and strict vs. nullable validators. Reuse it across `submission.py`, `workflow.py`, `library.py`, `review.py`, `invocation.py`, and all host adapters.
2. **Unify shared host-adapter primitives**:
   - Extract a shared `parse_save_options(args, profile, prefix)` + `preflight_output()` helper used by `codex_adapter`, `codex_skill`, `dsh_adapter`, `dsh_skill`, and `opencode_mcp`.
   - Extract a shared `ControllerRegistry` (or move `_controllers`/`_cancelled`/lifecycle tracking into `McpPeer`) so `CodexSessionTool` and `OpenCodeSessionTool` stop duplicating cancellation bookkeeping.
   - Retire legacy `opencode_mcp.py:dispatch()` once unit tests target `McpPeer` directly; promote symbols needed by `integrations/codex/probe_metadata.py` to a small public helper API instead of importing 6 `_`-prefixed internals.
3. **Consolidate Codex transports**: Share `codex_executable()`, the `DISABLED_FEATURES` list, CLI argument builder, and JSONL event parser between `memory_codex.py` and legacy `codex.py` (or retire `codex.py` in favor of a thin caching wrapper around `CodexMemoryExecutor`).
4. **Consolidate atomic file writes & eliminate `library.py` re-reads**:
   - Extract one `fbn/shared/atomic_io.py` helper (`atomic_write_bytes` / `atomic_write_json` with symlink checks and `0o600` mode) replacing the 4 separate implementations.
   - Cache or pass the `list()` result inside `SessionLibrary.remove()` and `record_user_review()` so mutations do not re-read and JSON-parse every summary file 2–3 times per HTTP request.
5. **Decompose `fbn/app/server.py`**: Replace the 318-line `make_server()` closure with a lightweight route table / per-domain handler modules (`routes_dashboard.py`, `routes_review.py`, `routes_library.py`, `routes_analytics.py`, `routes_session_analysis.py`) and one shared CSRF/origin middleware decorator.
6. **Eliminate hardcoded November 5 folder**: Replace `"task-summary-2026-11-05"` in `review.py`, `dashboard/submissions.py`, and `build_hosted.py` with a single helper that resolves the saved Settings default or falls back to the latest `task-summary-YYYY-MM-DD` directory under `data/local/` (retaining `task-summary-2026-11-05` only as a compatibility fallback if explicitly present).

### Priority 4 — Frontend Maintainability & Schema Single Source of Truth (1 Day)

1. **Un-minify checked-in web source files**: Format `web/dashboard/index.html`, `web/dashboard/dashboard.css`, `web/task-analytics/task-analytics.css`, and `web/shared/style.css` into normal readable multi-line source.
2. **Generate or share `SUBMISSION_SCHEMA` for the browser**: Instead of hand-maintaining a 20,321-character single-line copy in `web/task-summary/review.js:3`, either:
   - Emit a generated `web/shared/submission-schema.js` from `fbn/session_analysis/submission.py` (checked by `scripts/check.py`), or
   - Serve `/api/session-analysis/schema` locally and inject the schema file during `scripts/build_hosted.py`.
3. **Split `web/task-summary/review.js` (913 lines)** into focused modules: `restricted-validator.js`, `review-state.js`, `review-renderer.js`, and `library-controls.js`.
4. **Plan an explicit deprecation window for legacy pipelines**: Once restricted-submission workflows cover all needed Task Analytics and Dashboard views, document a deprecation plan for legacy `summary/`, `SessionLibrary` (`task-summary-library`), `transports/openai.py`, and triple route aliases (`/api/task-library`, `/api/task-summary-library`, `/api/summaries`).
