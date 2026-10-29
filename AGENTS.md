# FBN demo working instructions

## Glossary

- Vercel: the hosting platform serving the fictional demo at `https://fbn-demo.vercel.app`.
- Hosted demo: the production website using fictional sessions and each visitor's browser-saved edits.
- Stateless function: a request handler that reconstructs its inputs and keeps no shared persistent visitor database.

- Conceptual preview: the full intended interface and interactions, demonstrated with illustrative data even when capture is unavailable.

- FBN: FLock Benchmark Network.
- Codex: the coding-agent environment whose local usage this prototype captures.
- CodexBar: the open-source usage monitor used as one data source.
- Companion: the local collector and browser interface alongside Codex.
- Observatory: the model dashboard and six integrated concept views.
- Product mode: usage tracking and enrichment, or model dashboard; source selection is separate.
- Product tab: 00 Overall workflow, 01 task summary, 02 task analytics, or 03 FBN dashboard.
- Experience score: optional task feedback from 1 to 10, separate from acceptance and reuse.
- Capability map: a visual inventory separating implemented capture, reviewed feedback, and proposed integrations.
- Vertical slice: one complete user flow through input, processing, display, and a focused check.
- Configuration fingerprint: the recorded model, reasoning setting, host, and other known setup details for an attempt.
- Usage footprint: the interactions, time, tokens, and outcomes associated with that setup.
- JSON: a structured text data format; JSONL stores one JSON record per line.
- Summary library: private local copies of task and session summary files selected by the user for review and analytics.
- Adapter: a small component that translates one source into the prototype's data format.
- Smoke check: a short check that the main flow works.
- Synthetic fixture: fictional data for development, visibly separate from captured usage.
- Checkpoint: a short record of current state and the next action.
- Subagent: an additional worker assigned a bounded task with explicit file ownership.

## Mission and source of truth

Build the smallest useful local FBN workspace quickly. Keep its top tabs in 00–03 order: Overall workflow, task summary, task analytics, FBN dashboard. The task summary tab reviews saved summaries; task analytics combines the local session-analytics controls with the latest saved report. The FLock Observatory dashboard remains a separate saved-data view. Read `README.md`, `GOAL_STATE.md`, and the relevant part of `docs/architecture.md` when starting or resuming. Current code, actual source output, and focused checks establish what works; plans and old notes do not prove implementation.

The working local application implements plan slices 1–4. The goal objective explicitly authorized application implementation, local source reads, local servers, and focused browser checks. Maintain the existing working flow and complete authorized changes through verification without approval pauses for routine decisions. Native plugin packaging remains later work. The user authorized the fictional Vercel deployment at `https://fbn-demo.vercel.app`; actual personal capture stays local.

## Default loop: build, check, show, continue

1. Pick the smallest user-visible outcome from the board.
2. State the affected files and one or two checks that matter.
3. Implement the complete path with the simplest suitable code.
4. Run those checks and fix failures that break that path.
5. Show a runnable result; record non-blocking feedback and continue.

Use reversible assumptions and record them briefly. Do not add repeated planning approvals, stage sign-offs, mandatory review agents, coverage targets, full-suite reruns, or release reports to normal prototype work. Human feedback should steer the next slice; waiting for cosmetic feedback must not freeze independent work. Scope and data meaning still follow the user's instructions.

Use completion notifications or a blocking wait for long work. Avoid repeated short sleeps and unchanged status checks. Keep progress updates concise and useful.

## Small checks that matter

Block and repair only the affected flow when collection loses records, refresh duplicates tokens, source totals disagree without an explanation, feedback disappears, the page crashes, or private content enters an unintended output. Keep healthy sources and other slices working.

Run focused parser/aggregation checks for collection changes and one browser smoke flow for display/feedback changes. Add regression checks for actual counting or persistence bugs. Documentation-only work needs link/content/whitespace checks, not application tests. Broaden testing only for a changed shared path, a failure, or an unresolved concern.

Small spacing issues, extra visualizations, optional native packaging, cloud integration, and unsupported historical schemas belong in follow-ups. They do not block the first working demonstration.

## Data and product rules

- Read source logs and CodexBar output; never edit Codex's logs, database, authentication files, or CodexBar settings to make an import work.
- Prefer the installed CodexBar executable and its documented JSON output. Probe the installed version and help before relying on a command; upstream features can be newer.
- Keep CodexBar account/quota snapshots separate from session resources. Select one authoritative token source for each session and period; never add two readings of the same usage.
- Keep configuration fingerprints separate from usage footprints. Preserve turn-level model/effort changes and unknown values.
- System completion is not user acceptance. Follow-ups are not automatically corrections. Store reviewed feedback separately from any derived labels.
- Keep synthetic fixtures, actual personal usage, and user-entered feedback distinguishable throughout the display and calculations.
- Display unavailable, partial, stale, excluded, and measured-zero states explicitly. Show sample size and known-outcome coverage.
- Store personal datasets, local identity mappings, feedback, and parser offsets under ignored `data/local/`. Do not put raw prompts, credentials, tool arguments, emails, or account identifiers in tracked fixtures or reports.
- Use portable repository-relative paths in published guides. Keep private source specifications and installers ignored. Before publishing, run `python3 scripts/check.py` (all tests, archive synchronization and privacy) and `python3 scripts/check_repository_privacy.py` and review its findings, including the packaged skill archive; it checks current files, not historical commits.
- Serve the personal demo on `127.0.0.1`. Export only allowlisted summaries. The hosted Vercel demo uses fictional fixtures only: `scripts/build_hosted.py` builds browser assets, `web/adapters/hosted.js` keeps demo edits in browser storage, and `api/demo.py` reuses the engine in a temporary request directory. Never invoke live collection in the hosted path. Keep `.vercelignore` exclusions for local data, environment files, credentials, output and user documents; `.gitignore` alone does not control uploads.
- Preserve the source concept gallery and its complete feature set. The default dashboard and `source=demo` must show every original concept interaction with illustrative data. Missing captured data is never a reason to hide or simplify conceptual features. Keep measured-data exploration an explicit separate view; do not substitute it for the preview. Code lives here; leave the original gallery unchanged.
- Keep both product modes connected to the same saved task enrichment. Task links must select the correct segment. Test a feedback save through tracking, dashboard display, and return to that task after shared-path changes.
- The Observatory has three views: full conceptual preview (`source=demo`, with legacy `source=community` as an alias), actual personal enrichment (`source=personal`), and persistent fictional enrichment (`source=enriched`). Never fall back silently from actual data to fictional cohorts. Personal task ratings do not establish a community population.
- Keep outcome, correction count, reuse preference, and experience rating separate. Aggregate CodexBar cost must not become an invented task price.
- If copying CodexBar code, pin the source revision and preserve its MIT copyright and license notice. Start with an external executable adapter so a Swift fork is unnecessary.

## File ownership and maintenance

Ownership: `fbn/capture/` parses sources; `fbn/summaries/` owns task/session records; `fbn/companion/` owns local persistence, routes and dashboard projection; `web/` renders tracking and shared mode navigation; `web/observatory/` contains incorporated concepts and personal model views; `tests/` contains all grouped checks; `skills/fbn-task-summary/scripts/fbn/` is generated, never hand-edited; `data/fixtures/` contains fictional examples; `data/local/` contains ignored private state. `fbn/companion/dashboard.py` exposes allowlisted metadata through `/api/observatory`; reuse existing feedback/label writes rather than maintaining a second feedback store.

`web/shared/modes.js` and `web/shared/modes.css` own the four shared tabs. `web/workflow/index.html` and `web/workflow/workflow.css` own the three-step chart. `web/batch-review/` owns task-summary review, with `/plugin.html` redirecting to it; `session-analytics/` owns the separate analytics pipeline. Render imported strings as text; keep user-selected private summaries in the local summary library, not in URLs or the hosted demo, and clear transient reader content on reset or navigation. Preserve unknown versus measured zero/false. Reading a file does not import it into enrichment or dashboard totals. Carry source/date context through all four tabs.

Keep one active slice by default. Subagents are optional when the user or applicable instructions authorize delegation; they are not required. When delegating, assign disjoint files, clear inputs, and focused checks. Tell workers they are not alone and must preserve others' edits. Do not create worktrees or specialist sequences for a small change just to satisfy process.

At a milestone or handoff, update the board and short checkpoint in `GOAL_STATE.md` with the working command, evidence, unresolved issue, and next action. Keep it under 120 lines. Do not rewrite the plan or checkpoint after every edit. Keep the original plan archived in `docs/history/PLAN.md`. Update `docs/architecture.md` for a material architecture or metric decision; put longer observations in `docs/` only when useful.

Every behavior-guiding file created or materially edited must have a near-top `## Glossary` defining its terms. Explain necessary technical terms in user-facing answers.

Before work, inspect repository status and preserve unrelated changes. Keep artifacts in this repository and do not modify unrelated projects. Follow existing user authorization for commits, pushes, deployment, or external sharing; do not infer that planning or local prototyping authorizes those actions.

## Handoff

Report what works, how to run it, what was checked, and the exact next slice. Distinguish collected data from placeholders and observed behavior from assumptions. Do not present this local companion as an installed Codex plugin, a public benchmark, or proof of which provider actually served a model.
