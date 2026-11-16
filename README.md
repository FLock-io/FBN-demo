# FBN task workflow

## Glossary

- FBN: FLock Benchmark Network.
- OpenCode Desktop: an agent app that exports sessions. OpenCode Go: the service that runs FBN’s evaluator for those exports.
- pi: a coding-agent harness whose saved session files FBN can read. pi extension: a plug-in that adds a command to pi.
- DSH: DeepSeek Harness Desktop, an agent app that exports structured session logs.
- Task: one user objective. Session: one conversation, which may contain several tasks.
- Summary: a saved account of the conversation, reported model setup, usage and outputs.
- Reviewed feedback: answers supplied by a person; separate from automatic interpretation.
- Configuration: the reported model and reasoning setting used for the work.
- Reasoning setting: the configured level of reasoning effort for a model. Token: a unit of model input or output used to measure usage.
- Work turn: one cycle of agent work. File fingerprint: a value used to detect changed file contents.
- JSON / JSONL / CSV: structured text records / one record per line / a text table.
- API: the interface used by browser pages to request local data or actions.
- Skill: reusable agent instructions and summary helpers. Portable bundle: a generated ZIP archive containing the skill and its required executable code.
- Snapshot: a fixed copy of selected data, which changes only when exported and deployed again.
- Fixture: fictional input for examples and tests. Vercel: the platform used for the fictional hosted demonstration.

## Three components, one application

This repository captures work, reviews the evidence, analyses selected sessions and displays comparisons. One Python application serves all three components; the browser uses plain JavaScript and shared navigation.

```text
Local conversations or saved summary files
                    ↓
01 Task summary: capture → inspect → review → select
                    ↓
02 Task analytics: inspect saved classifications, outcomes and coverage
                    ↓
03 Dashboard: aggregate → compare → explore
```

| Component | Responsibility | Maintained source | Browser source |
|---|---|---|---|
| Task summary | Create task/session records, inspect files, save human reviews, manage the private library and analytics selection | `fbn/session_analysis/summary/` | `web/task-summary/` |
| Task analytics | Browse saved classifications, outcomes, signals and coverage | `fbn/session_analysis/analysis/` | `web/task-analytics/` |
| Dashboard | Present saved activity and feedback, compare configurations and show separately captured task outcomes | `fbn/dashboard/` | `web/dashboard/` |

The workflow overview is shared help, rather than a fourth component. Task summaries remain reviewable, but the current analytics pipeline accepts **whole-session summaries only**. A session is never treated as one reviewed task by assumption.

## What the summary captures and analytics adds

### Task summary: capture the work

A summary saves the available conversation and its metadata. It can cover one task or a whole session. Extraction uses local records and rules; it does not ask a model to judge the work.

| Metadata | What is saved | Where it comes from |
|---|---|---|
| Record identity | Summary identifier, revision, creation time and record format version | Generated when saving |
| Scope and execution status | Selected task/session range, completed or interrupted status, and whether the recorded interval is complete | Recorded work events |
| Requests and outputs | Initial request, subsequent instructions, assistant updates and final responses, linked to their messages | Extracted conversation text |
| Message details | Speaker, timestamp, message identifier, message type and which message it responds to | Extracted records and matching rules |
| Tool activity and attachments | Recorded tool calls, arguments/results and attachment references; attachment contents are not extracted | Available tool/message records |
| Model setup | Reported model, reasoning setting, provider, Codex version/interface and permission settings | Available source metadata |
| Setup changes | Ordered stretches using each setup, with their work-turn counts, execution statuses and token totals | Calculated from recorded work turns |
| Timing and activity | Start/end times, elapsed minutes, work turns, subsequent user instructions, tool-call totals and counts by tool | Calculated from available records |
| Token usage | Input, cached input, output, reasoning output and total tokens, with flags showing missing or partial usage | Recorded usage and calculated totals |
| Suggested follow-up labels | Rule-based guesses about subsequent instructions, plus message links; these are unreviewed suggestions | Local matching rules |
| Capture quality and traceability | Extraction versions, source fingerprint, capture time, excluded records, coverage flags and known limitations | Generated during extraction; some details depend on capture mode |
| Optional human review | Will use: yes/no; satisfaction: positive/neutral/negative; worked-as-intended score: 1–5; review time and matching summary version | Entered by a person in the reviewer and saved separately |

Whole-session extraction leaves work category, difficulty and outcome judgments unknown. Missing measurements remain unavailable rather than becoming zero.

### Task analytics: interpret the evidence

Analytics interprets selected **whole-session summaries**, checks evidence references and calculates totals. The model generates interpretations; code validates them and calculates the counts below.

| Metadata | What is generated | Level |
|---|---|---|
| Work description | Objective and a short description of the task type | Per session, model interpretation |
| Work category | Primary and secondary categories: coding, research, writing, data, operations, other or unknown | Per session, model interpretation |
| Difficulty and scope | Routine/complex/unknown difficulty, whether multiple objectives are present, supporting evidence and explanation; no task count or task segmentation | Per session, model interpretation |
| Follow-up intent | Correction, refinement, clarification, new requirement, exploration, authorization, status request, topic change, other or unknown | Per subsequent user message, model interpretation |
| Reaction events | Acceptance, partial acceptance, rejection, iteration request, positive/negative experience, success/failure report or withdrawal; linked to the result being discussed | Per relevant message, model interpretation |
| Acceptance | Accepted, partially accepted, rejected or unknown | Per session, validated automatic assessment |
| Satisfaction | Positive, mixed, negative or unknown | Per session, validated automatic assessment |
| Success | Succeeded, partially succeeded, failed or unknown | Per session, validated automatic assessment |
| Evidence behind judgments | Exact quotes, source/result message references, judgment scope, whether it applies to the latest result, basis, confidence, explanation and reasons for unknown outcomes | Per judgment; model output checked against the source |
| Iteration state | Whether changes were requested, their kinds, and whether the request is open, has an unconfirmed response, was closed by the user or remains unknown | Per session, calculated from validated events |
| Correction and outcome signals | Observed corrective-message counts, follow-up counts, unresolved intents, success/failure reports, negative-experience signals and acceptance after corrections | Per session, calculated from validated events |
| Acceptance timing | Explicit acceptance timestamp and minutes from session start, when the evidence and single-objective scope allow it | Per session, calculated when available |
| Analysis quality | Message/tool coverage, validated/rejected quotes, unsupported claims changed to unknown, warnings and attachment-reference counts | Per session, validation results |
| Activity and outcome totals | Work turns and distinct sessions by model/reasoning setting over 7/30/60 days; category and outcome distributions; correction/iteration counts and rates; sample sizes and unknown/missing-data counts | Across analysed sessions, calculated |
| Human review totals | Will-use counts, satisfaction distribution, worked-score average/distribution and answer coverage, overall and by work model/reasoning setting | Across selected sessions, calculated from human reviews |
| Run traceability | Input identities, revisions and fingerprints; evaluator model/settings; pipeline versions; run times/status; failures and evaluator token usage, where available | Per analysis run, recorded by the pipeline |

Model setup, original token usage and session timing are carried forward from summaries, not independently remeasured. Confidence labels are estimates, not measured probabilities. Human ratings stay separate from automatic judgments, and insufficient evidence produces **unknown** outcomes. Neither step establishes actual financial cost, human active/repair time, later adoption or defects, or independently verified model identity.

The saved outputs include individual session analyses, readable reports, downloadable tables and data for dashboard comparisons.

## Start locally

Python **3.9+**, including its standard library, runs the application and summary helpers. No package installation is required. Local capture uses macOS/Unix file locking and optionally the installed CodexBar usage monitor. Development checks also require Node.js.

From the repository root:

```bash
python3 run.py
```

Open the [workflow](http://127.0.0.1:8775/workflow.html), [task summary](http://127.0.0.1:8775/batch-review/index.html?mode=actual&source=personal), [task analytics](http://127.0.0.1:8775/?mode=actual&source=personal), or [dashboard](http://127.0.0.1:8775/observatory/index.html?source=personal).

Use `--port 8786` for another port; `--help` lists source and refresh options. The personal server binds to `127.0.0.1`. Restart an existing server after updating the source layout. `python3 -m fbn serve` starts the same application.

Task Summary opens the default folder saved in Settings, or the November 5 folder when no default is saved. Task Analytics reads the analysis embedded in the summaries under that folder. The dashboard uses the same batch to compare usage and feedback by configuration.

## Source and local data

```text
FBN-demo/
├── fbn/
│   ├── session_analysis/ # Canonical capture, combined workflow, analysis, review and skill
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

## Unified session skill and commands

The single canonical skill is [FBN Session Analysis](fbn/session_analysis/skill/SKILL.md). One invocation captures a session, generates a grounded narrative and evidence, assesses the original dialogue and produces a restricted submission. Both stages use the evaluator pinned for the selected source. Codex sessions use `gpt-6-luna` with medium reasoning. OpenCode and DSH sessions use OpenCode Go with `deepseek-v4.1-flash` and high reasoning. pi sessions use the same Codex evaluator as Codex sessions. In pi, the `/fbn-session-analysis` command from `.pi/extensions/fbn-session-analysis.ts` analyses the current conversation; saved pi session files use `--source-harness pi` (see the [usage guide](docs/usage.md#pi-sessions)). See [DSH setup and usage](docs/usage.md#deepseek-harness-desktop) for saved exports and the local current-chat skill.

- [ ] Document how to configure and verify an explicit write grant for DSH report folders. In **Workspace Write** mode, a folder outside the chat's workspace, such as a shared `local-working-data` directory, needs an entry in the Desktop profile's `sandbox-policy.config.additionalWritableRoots` list. Otherwise the skill reports `output_permission_denied`.

```bash
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE
```

Detailed content stays in memory by default. Restricted JSON saves automatically under `data/local/task-summary-YYYY-MM-DD/`, using the Shanghai date and a session label plus a random identifier. Set `--session-name fbn-session-analysis` for a descriptive filename; otherwise the source filename supplies the label. `--save-submission` without a path uses that default, `--save-submission submission.json` overrides the file, and `--no-save-submission` returns a preview without saving. Independently add `--save-private-archive private-session-archive.json` to save detailed local content. A filename or submission save never enables detailed saving. No upload occurs. In-session use asks the three optional feedback questions once; batch use collects later answers in the existing reviewer without rerunning a model.

The maintained implementation and imports live under `fbn/session_analysis/`. The obsolete forwarding packages have been removed. Existing private records, identities and storage paths remain unchanged. `task-summary`, `batch-summary` and `analytics` remain maintenance commands with their previous detailed persistence behaviour.

Build the portable skill using `python3 scripts/build_skill.py`; the ignored output is `output/build/fbn-session-analysis.zip`. The bundle includes the same implementation, prompts and model configuration. See the [usage guide](docs/usage.md) for options, source cutoffs, recovery and feedback.

Live operation requires an installed, authenticated Codex runtime. No-save is an application rule: detailed workflow content stays in memory and application diagnostics exclude payloads. Codex runs with ephemeral sessions and history disabled, without an added operating-system write block. This does not guarantee the absence of Codex-managed runtime files. Exact model access failures stop without fallback; mocked checks do not establish live account access.

## Personal use and fictional demonstration

Local use can read private saved conversations and persist reviews. Running analytics sends the retained evidence to the chosen evaluator; preparing, validating and regenerating reports do not call a model. Human ratings and model interpretations remain distinct. Reported configuration is not independent proof of which provider served a model.

A separately built read-only snapshot can share explicitly selected local data behind verified deployment protection. Its export and static staging procedure are in the [development guide](docs/development.md); the snapshot does not update automatically. Anyone able to view it can retain a copy of its data.

The [hosted demonstration](https://fbn-demo.vercel.app) uses fictional dashboard inputs. Browser-selected summary files remain in page memory and reviews can be downloaded; the hosted service cannot persist a personal library, read local folders or launch analytics. The recorded address does not establish that this revision is deployed.

## Documentation and checks

- [Usage](docs/usage.md): operate the three components and their command-line tools.
- [Architecture](docs/architecture.md): ownership, data boundaries, dependencies and routes.
- [Development](docs/development.md): checks, portable builds and fictional hosting.
- [Historical reference](docs/history/README.md): dated designs and checkpoints; earlier source is in Git.

Run the complete verification with `python3 scripts/check.py`. It includes component and integration tests, browser-code tests, JavaScript syntax, a temporary portable build and maintained-source privacy checks. Server tests need permission to bind temporary local ports. No deployment is performed by this command.
