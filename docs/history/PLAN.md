# FBN demo — skill follow-up and companion baseline

Archived evidence: paths and version claims describe the earlier layout. See the [current README](../../README.md) and [architecture](../architecture.md).

Updated: 22 October 2026, Asia/Shanghai. Status: the one-task fingerprint skill and standalone helper are implemented in `FBN-summary-skill/`, with detailed conversation capture and simple message classification enabled by default. Companion slices 1–4 and the two-mode integration remain the existing baseline; commands and verification are in `README.md` and `GOAL_STATE.md`.

## Glossary

- Skill: reusable instructions and supporting files loaded by an agent, using the host's existing tools and permissions.
- Task fingerprint: a configuration fingerprint and usage footprint for exactly one user objective, kept as separate parts.
- Batch processing: one offline command processing multiple saved session files with a separate incremental checkpoint.
- Deeplink: a `codex://threads/<thread-id>` link identifying a saved Codex conversation.
- CSV: comma-separated text columns, used alongside JSON for lists of thread links.
- Harness: the application, instructions, tools, permissions and execution environment surrounding a model.

- Conceptual preview: the full intended interface and interactions, demonstrated with illustrative data even when capture is unavailable.

- FBN: FLock Benchmark Network.
- Proof of concept: a small working demonstration that tests feasibility and usefulness.
- CodexBar: the open-source monitor for AI account usage and local token-cost history.
- Codex: the agent environment providing the user's local session records.
- Companion or sidecar: a separate local process and interface alongside an application.
- Observatory: the model dashboard incorporating the six FBN concept views.
- Product mode: usage tracking and enrichment, or model dashboard; distinct from choosing actual or fictional data.
- Experience score: an optional 1–10 task rating, separate from outcome and reuse preference.
- Plugin: an installable host extension; the first companion does not assume native Codex interface insertion.
- CLI: command-line interface, an executable invoked by a script or terminal.
- JSON / JSONL: structured text data / one structured record per line.
- SQLite: the small local database used for persistent prototype state.
- Adapter: code that translates one source's records into a shared format.
- Vertical slice: a complete input-to-visible-result flow.
- Configuration fingerprint: the known setup for an attempt, including reported model and reasoning effort.
- Usage footprint: the task interactions, resources, and outcomes for that setup.
- Task / attempt / session: a user objective / one effort with a configuration / a Codex chat record. These are different units.
- Cohort: a group of comparable tasks used in a displayed calculation.
- Correction: a user intervention to repair an error, distinct from clarification or a new requirement.
- Outcome coverage: the fraction of tasks with an explicitly recorded outcome.
- Idempotent import: importing the same data again leaves counts unchanged.
- Provenance: the source and method behind a value; it is not proof of model authenticity.
- MCP: Model Context Protocol, a way to expose tools to an agent; optional for later packaging.
- MIT license: the permissive license used by CodexBar, requiring its notice when copying substantial code.
- CSS: style sheets that control the browser interface's layout and colors.

## Current direction — 22 October

The offline batch extension processes explicitly selected saved sessions without a running app or model call. CSV/JSON lists of thread deeplinks are the preferred input, resolved against local saved/archived records; explicit directory mode remains available. It reuses rich extraction and control exclusions but emits `fbn-session-summary-1` with explicit potentially multiple-task scope. Changed sources rebuild their full eligible history; `.fbn-batch-state.sqlite3` keeps stable revisions/publication recovery separate from frozen single-task state. Active/incomplete sources are deferred, individual failures are reported, and outputs remain private. Generative accounts, task segmentation and dashboard ingestion remain outside this extension.

The user authorized detailed conversation capture by default, simple proof-of-concept message classification and automatic exclusion of this skill's invocation/control dialogue. Version 0.2.0 adds those defaults to private local task summaries, with a task narrative based on captured work and a content-free redacted export. The companion's persistent metadata capture and fictional hosted path remain separate. No new observer, model call, global installation, receiving service or deployment is needed for this slice.

The implemented follow-up is [the one-task fingerprint skill](../../skills/fbn-task-summary/README.md), based on [the build plan](2026-10-19-fbn-task-fingerprint-skill-build-plan.md) and [the 19 October session summary](2026-10-19-1602-fbn-session-summary-skill-direction.md). It supports explicit invocation in Codex, capture of one just-finished task, boundary review, optional outcome/experience feedback, and a local JSON summary with optional redacted file export. The receiving FBN service and interpretation across summaries remain future work.

The helper proves exact chat selection, frozen task boundaries, explicit usage-turn attribution and exclusion of skill-control activity through focused tests. It reuses the parser and shared feedback validation without starting the background companion or CodexBar. See the skill guide for direct-path invocation, examples, limits and verification.

Sections 1–13 below retain the companion's earlier design and implementation baseline. Their deferral of a usage skill in slice 5 is superseded by this implementation; native embedded panels and community infrastructure remain deferred. The skill bundle is saved locally and has not been installed into user-level discovery or connected to an upload service.

## 1. Captured request and intended experience

Create a working FBN plugin concept that uses CodexBar's information capture and the user's own Codex sessions. Preserve the complete conceptual preview with illustrative data, and provide separate captured-usage views connecting configuration, interactions, resources, and optional outcome feedback. Captured data availability must not gate conceptual features.

The development process must be very rapid. Use small complete flows and a minimal experiment record. No repeated approval gates or heavyweight release machinery for local iteration. The subsequent goal objective explicitly authorized building and verifying slices 1–4.

Run repository commands from the root of your own clone.

The target user journey is: open the local FBN page → see recent Codex sessions → inspect one session's configurations, interactions, tokens, timing, and source coverage → label its task and outcome → refresh without losing feedback → view personal patterns by task type and configuration.

## 2. Smallest useful build

Start with a macOS local companion rather than modifying CodexBar or depending on a native Codex panel integration. Use the installed CodexBar CLI for usage/resource snapshots and a bounded read-only Codex log adapter for session detail. Reuse the concept pages' visual language and interactions.

Included in the first working demonstration:

- Import the last seven days of this user's local Codex sessions, with a date range and project filter. Include archived sessions in the selected range when available. Mark the current day and active sessions as incomplete; do not make them appear as complete daily totals.
- Show CodexBar account usage separately from session tokens and estimated cost, with each source's timestamp, period, and status.
- Show a session list and an interaction inspector with per-turn reported model, effort, runtime, observed tool names, system status, and available resources.
- Start with one provisional task per session. Let the user split it at turn boundaries and link tasks across chats; preserve unknown boundaries until reviewed.
- Record optional category, outcome, correction labels, switch reason, and willingness to reuse. Persist feedback locally and visibly distinguish it from observed telemetry.
- Add manual refresh and then lightweight incremental refresh while the local app is open; restarting resumes from stored offsets.
- Keep all six concept surfaces and interactions available in the illustrative preview. Wire saved data incrementally, starting with Task Atlas, Plugin Companion, and Interaction Lens; that wiring must not reduce the preview.
- Offer a redacted summary export and a clearly marked synthetic mode for demonstrations.

Deferred from the first demonstration: public community collection, identity accounts, cloud synchronization, model attestation, token incentives, automated grading, other agent hosts, a CodexBar fork, and native marketplace packaging. These are extensions, not prerequisites for seeing actual personal usage.

## 3. What each source can supply

| Need | First source | Display / handling |
|---|---|---|
| Account usage windows and reset time | CodexBar usage JSON | Account-level snapshot, not attributed to a task or model |
| Tokens and estimated resource cost | CodexBar cost JSON; local records where needed | Capability probe must establish fields and granularity before using them |
| Session discovery and turn configuration | Local `sessions/` and `archived_sessions/` JSONL | Read-only, date-bounded; current thread settings do not overwrite older turns |
| Tool use and interactions | Local message/event records | Tool names and event metadata only by default; tool arguments and outputs excluded |
| Category, task boundaries, correction intent | Manual labels first | Unknown until reviewed; optional local inference later, visibly labelled |
| Acceptance and reuse preference | Optional feedback | No feedback means unknown; system completion does not imply acceptance |
| Actual payment or human repair time | Not established by these inputs | Unavailable; cost is an estimate and elapsed time is not active work |
| Complete enabled plugin/skill bundle | Not established by tool-call names | Unknown initially; observed calls are not the enabled-tool inventory |

CodexBar's installed helper is `/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI`, version `0.73.0`. `cost --help` locally confirms JSON output, `--days`, `--group-by project|session`, and `--provider-native-only`. The command is not on the current shell's PATH. Use the absolute helper path rather than installing a system symlink.

**Actual payload compatibility and bounded token comparisons are now checked.** Cost JSON contains daily/model/project aggregates but no individual session rows. Account quota is available through the running local server; unavailable states remain supported. New upstream features must not be assumed available in the installed version. [CodexBar CLI documentation](https://github.com/steipete/CodexBar/blob/main/docs/cli.md)

CodexBar is reusable under the [MIT license](https://github.com/steipete/CodexBar/blob/main/LICENSE). Prefer an executable adapter first. If a needed field is absent, inspect its reader at a pinned upstream revision and either implement the narrow local reader or copy a bounded module with its notice; avoid a full Swift build detour.

## 4. Lean architecture and interfaces

Default stack: a Python collector/server with SQLite for local state and plain browser JavaScript/CSS adapted from the existing gallery. Use standard-library code where it is sufficient. This avoids a framework migration and fits the existing pages. A small dependency is acceptable if it saves substantial work; record it and keep startup simple.

```text
CodexBar usage + cost JSON ─┐
                            ├─ adapters → normalized local store → browser pages
Codex session JSONL ────────┘                  ↑
                                    reviewed user feedback
```

Planned layout (create folders as they become useful):

```text
collector/            source adapters, import, aggregation, local server
app/                  pages, shared UI, feedback interactions
schemas/              versioned record definitions
tests/                focused parser/counting/persistence/browser checks
data/fixtures/        fictional tracked examples
data/local/           ignored database, offsets, source mappings, snapshots
output/local/         ignored personal screenshots and summaries
plugin/               optional later host integration
```

Minimal server interface: `GET /api/status`, `GET /api/sessions`, `GET /api/sessions/{id}`, `GET /api/summary`, `POST /api/refresh`, `PUT /api/tasks/{id}/feedback`, and `GET /api/export`. Keep collection in the local server, never in browser code. Validate writes; restrict them to the same local origin and bind to `127.0.0.1`. No browser-provided arbitrary source paths or shell command strings.

Implemented commands: `python3 -m collector import --days 7`, `python3 -m collector serve --host 127.0.0.1 --port 8775`, and `python3 -m unittest discover -s tests`. `run.py` also starts the dashboard from any working directory; see `README.md`. Choose a free port if needed.

Use a local installation identifier and opaque IDs in summaries. Keep raw session/path mappings private. Every derived value retains source kind, source locator, parser version, collection time, period, and status. Source paths stay local and are excluded from export.

Minimal records:

| Record | Core fields |
|---|---|
| Source snapshot | Source, executable/parser version, period, bucket timezone, captured time, status, error category |
| Session | Opaque ID, local source mapping, start/end, project alias, system state, coverage |
| Task | ID, session/turn links, boundary-review state, category and difficulty with label source |
| Attempt | Task, turn range, configuration ID, start/end, transition reason, parent linkage |
| Configuration | Reported provider/model, effort, host/runtime, known permission context; enabled bundle unknown |
| Interaction | ID, turn/attempt, timestamp, observed event, optional reviewed intent; no raw content by default |
| Resource | Session/attempt, interval, token categories, authoritative source, cost estimate/rate metadata |
| Feedback | Task/interaction, outcome, correction labels/count where known, reuse preference, review time |

Do not allocate a session's total proportionally across models or turns. If CodexBar returns only a session aggregate, show it at that scope. Turn-level attribution needs sufficient direct source evidence.

## 5. Counting, privacy, and refresh rules

- Choose one authoritative token source per scope. CodexBar and FBN's direct reader are alternatives/reconciliation inputs, never additive duplicates.
- Prefer stable native usage identities where actually present. For older cumulative counters, difference compatible snapshots within their scope; handle resets, compaction, missing counters, and replay explicitly. Never sum cumulative snapshots.
- Preserve input/cached-input and output/reasoning categories without counting subset fields twice. A missing field is unknown, not zero. Record unsupported schemas as partial coverage.
- Reconcile one selected session and one bounded aggregate against the same source window and timezone. Keep unreconciled rows visible with a warning rather than presenting false exactness.
- Import offsets and source fingerprints make unchanged reimports idempotent. Retain a trailing incomplete JSONL line for the next refresh; never advance past it. Detect truncation/replacement and safely rebuild that source.
- Publish a refreshed snapshot atomically. Prevent simultaneous imports; keep last-good data on a failed refresh and mark its age. CodexBar failure does not block direct session parsing, and vice versa.
- Session timestamps can support elapsed duration. They do not establish active human time, idle time, correction time, or total duration by summing overlapping tool calls.
- Read only the selected dates and source folders. No credential/config dumps or browser-cookie collection. Account fetching stays inside CodexBar's supported behavior.
- Store allowlisted metadata locally; do not copy raw conversation logs into the repository. A later local text preview or classifier is explicit opt-in, independent of the basic capture.
- Manual category/outcome/correction controls must work without reading prompt content. Do not silently feed conversations to a remote classifier.
- Exclude is a local reversible visibility choice. Resetting feedback does not delete source logs. Export has an explicit allowlist and excludes paths, raw IDs, text, arguments, and identities.

## 6. Pages and metrics

Preserve the original gallery at `../conceptual-design/`. Borrow its ivory/white surfaces, green accents, orange correction events, responsive layouts, and labelled controls.

| Existing concept | First implementation use |
|---|---|
| 05 Plugin companion | Primary personal home: sessions, selected task, configuration, resources, feedback |
| 01 Task atlas | Actual personal category/configuration patterns, with unknown-category and small-sample states |
| 02 Interaction lens | Event timeline and reviewed correction/clarification/new-requirement/exploration labels |
| 03 Value frontier | Add only when task cost/time attribution is sufficient; otherwise show unavailable axes |
| 04 Comparison lab | Later descriptive comparison of similar personal task groups; show mixed configurations separately |
| 06 Community experience | Optional local personal ratings preview; no community population or submission claims |

Use the existing definitions with explicit denominators:

- Confirmed low-repair acceptance: explicitly accepted tasks with a known correction count at or below a selectable threshold / all included tasks. Unknown outcome or correction count cannot qualify for the numerator.
- Outcome coverage: accepted, partly done, or unsuccessful / all included tasks. Show unknowns separately.
- Reuse preference: yes / answered feedback, with maybe/no/unknown counts displayed.
- Correction burden: reviewed corrections and known-count coverage; unlabeled follow-ups do not become zero corrections.
- Estimated cost per accepted task: all known included cost / accepted task count, retaining unsuccessful/unknown task cost. If cost coverage is partial, label the result partial; zero accepted tasks produces unavailable.

Group configuration comparisons by task category and reviewed difficulty where possible. Mixed-configuration tasks retain their full history and appear separately until attribution is defined. Small or unmatched personal samples support exploration, not causal rankings or public model-quality claims.

Implementation detail: automated-review sessions remain visible in resource capture but are excluded from user-task quality denominators by default. Cost per accepted task is visibly unavailable because the installed source does not expose individual task cost. Reviewed labels are stored separately from source events; no text classifier is used.

## 7. Rapid delivery slices

Time boxes are focused-work estimates, not approval stages. Aim for the first real-data screen within 2–4 hours and a useful personal demonstration in 1–2 focused working days. If a source investigation exceeds its time box, display its gap and continue with the healthy path.

| Slice | Working result | Focused check | Time box |
|---|---|---|---|
| 1. Source-to-screen | Probe installed JSON; import selected recent sessions; show session list and one resource/configuration card | One row matches a source; rerun import has unchanged totals | 2–4 hours |
| 2. Feedback loop | Label category/outcome/corrections/reuse; split/link tasks; persist across reload | Save → reload → same feedback and recomputed summary | 2–4 hours |
| 3. Useful pages | Companion + Atlas + Lens share actual normalized data | Filter/inspect/relabel works; unknown denominators remain correct | 3–5 hours |
| 4. Ongoing capture | Incremental refresh, restart resume, source health, redacted export, synthetic mode | Append/reimport/restart without duplication; failed source preserves healthy data | 2–4 hours |
| 5. Optional packaging | A minimal host plugin/tool wrapper opens the companion or reads its redacted summary | Fresh install/use only if packaging is requested | Separate time box |

Only build a real host plugin after the companion flow works. Investigate supported packaging then; do not assume a native embedded panel or passive hooks exist. A possible thin wrapper exposes local summary/feedback through MCP and provides a usage skill. It must not launch another inference session to observe existing sessions.

The [official Codex app-server documentation](https://learn.chatgpt.com/docs/app-server) describes a client integration surface. It does not establish passive attachment to every conversation already open in the desktop app. The first build therefore uses local records; changing the user's host or intercepting its connection is outside this scope.

## 8. Lightweight management

Keep one short board in `GOAL_STATE.md`: next, in progress, working, and later. Update it at milestones/handoffs, not every code edit. Use a compact experiment entry only when there is something to learn: question → changed files → command/data window → finding → continue/pivot/defer.

The core owner finishes a slice end to end. Optional delegated work has disjoint file ownership; no compulsory planner → builder → reviewer sequence. Dependencies are simple: source-to-screen precedes resource graphs; feedback precedes acceptance metrics; reliable refresh precedes ongoing use. Cosmetic work and optional pages can proceed independently.

Ask for input only when a missing choice materially changes behavior or data handling. Choose routine reversible details locally. Keep public deployment, private-data sharing, and wider benchmark claims as separately requested work; do not add them to local iteration.

## 9. First demonstration walkthrough

1. Start one documented local command and open the companion.
2. Import the selected seven-day window and see actual sessions and source-health timestamps.
3. Open one completed session and one active/interrupted session; inspect configuration changes and known/unknown resources.
4. Label a task's category and outcome, review a correction label, and split/link a task where needed.
5. Reload and confirm the feedback persists; filter the Atlas and inspect the Lens.
6. Refresh unchanged input, then refresh after new source records; counts change only for new usage and feedback stays intact.
7. Temporarily make one source unavailable and confirm the other still refreshes while stale data is labelled.
8. Export a summary and confirm excluded private fields are absent; switch to synthetic mode for a shareable demonstration.

The first proof of concept is useful when this walkthrough works, one bounded token comparison reconciles or is explicitly marked incomplete, and the user can understand the pages without reading implementation notes. Visual review supplies feedback for the next iteration; it is not a separate committee gate.

## 10. Practical risks and shortcuts

| Uncertainty | Fast response |
|---|---|
| Installed CodexBar payload lacks a needed session field | Keep its aggregate card; get session metadata from the direct reader; avoid a fork |
| New local schema or token reset | Mark partial, preserve raw source, add one minimized fictional regression fixture |
| Quota capture fails or needs existing account access | Leave quota unavailable and continue local session import |
| User gives little feedback | Show usage footprint and unknown outcomes; do not invent acceptance |
| Session contains several objectives | Use provisional boundaries plus split/link controls |
| Native plugin integration consumes the time budget | Demonstrate the local companion and defer packaging |

Detailed checked sources and reference-process links are in [docs/SOURCE_NOTES.md](SOURCE_NOTES.md).

## 11. Two-mode integration, 15 October

The updated product flow is capture → enrich → compare. CodexBar and Codex provide capture today; a custom plugin and owned agent harness remain future work. This integration joins the existing enrichment application and conceptual Observatory in this repository.

The shared top navigation switches between usage tracking and enrichment at `/` and model dashboards at `/observatory/index.html`. All six concept pages are included under `app/observatory/`, preserving the original gallery. Tracking source/dates pass into model views; task links return to the correct saved segment.

The Observatory supports actual personal enrichment, persistent fictional enrichment for demonstrations, and the original fictional community preview. `/api/observatory` projects allowlisted tasks, event metadata, known resources, and feedback from the existing SQLite-backed data; it uses the same feedback and interaction-label writes. An optional experience score extends task enrichment without combining satisfaction, acceptance, or correction burden.

Task Atlas, Interaction Lens, Value Frontier, Comparison Lab, Enrichment Companion, and Community Experience now work with saved personal/demo enrichment. Missing task prices remain unavailable; value comparisons use recorded tokens or completed elapsed intervals. Mixed configurations stay separate. Personal ratings count tasks from one participant. Broader community results are illustrative until a multi-user collection service is built.

The completion check is one synthetic task saved in tracking, visible in the model views, updated through the experience matrix, and reopened with the same feedback. Also check all concept routes, source separation, unknown denominators, private-field exclusion, and a narrow layout. This is a local implementation slice, with no new approval stage.

## 12. Preserve the complete preview, 15 October

The default dashboard and `source=demo` use the full original concept renderers and illustrative cohorts across all six pages. Existing `source=community` links remain compatible aliases. Missing capture or enrichment never hides planned features or replaces the conceptual interface with a reduced view. Personal saved data remains an explicit `source=personal` view; the persistent fictional feedback pipeline remains available as `source=enriched`. Test preview loading without a working data API, and exercise the full Community Experience chart, matrix, filters, details, and feedback form.

## 13. Permanent hosted demo, 15 October

The user authorized deployment to Vercel at a stable production URL. Preserve the complete conceptual preview and every existing interaction. Keep actual capture in the local companion; the hosted build uses fictional fixtures and per-browser saved enrichment only. A small stateless Python endpoint reconstructs temporary engine state for the requesting visitor, retaining the existing task, feedback, link and label behavior without adding shared storage. Package browser assets separately, explicitly exclude local data and credentials from uploads, and verify the hosted four-tab journey and feedback persistence.
