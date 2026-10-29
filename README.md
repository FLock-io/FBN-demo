# FBN task analytics workspace

## Glossary

- Embedded image bytes: image contents encoded inside a summary, rather than a reference to an image file.
- Output alias: a field name pointing to an identical retained output; stored in `output_aliases`.

- FBN: FLock Benchmark Network, the initiative explored by this prototype. The repository is named `FBN-demo`.
- Codex: the agent environment supplying saved conversation records. CodexBar is a separate application supplying account usage and aggregate estimated cost.
- Task / session / turn: one user objective / one conversation that may contain several objectives / one cycle of agent work.
- Configuration fingerprint / usage footprint: the reported setup / its recorded interactions, resources and outcomes. These remain separate.
- Companion: the local collection service and usage-enrichment interface. Observatory: the consolidated model dashboard.
- Skill: reusable agent instructions and supporting tools. This repository's portable skill is `fbn-task-summary`.
- Conceptual preview: the intended interface using illustrative data. Hosted demo: the fictional version served on Vercel, the hosting platform.
- Reviewed feedback: explicit answers about outcome, corrections, experience or willingness to reuse; separate from automatic suggestions.
- JSON / JSONL / CSV: structured text records / one JSON record per line / a comma-separated text table.
- Schema: a record's named format and field rules. API: the web interface used by the browser. CLI: a command-line interface.
- CI: continuous integration, automated checks for repository changes. URL: a web address.
- SQLite: the local database format. Checkpoint: saved processing state used for safe reruns and recovery.
- Deeplink: a `codex://threads/<thread-id>` link identifying a conversation; batch processing resolves it against local files.
- Generated runtime: a copy built from maintained source code for use outside this repository. ZIP: its portable archive format.

## What this repository contains

One workspace connects **capture → review → understand**. It currently has three working entry points sharing Python code, with different data and storage boundaries:

| Entry point | Use it for | Current behavior |
|---|---|---|
| [Local companion](fbn/__main__.py) | Collect usage, review tasks and explore saved feedback | Metadata-only capture into local SQLite; four connected interface tabs and one consolidated dashboard |
| [Portable summary skill](skills/fbn-task-summary/README.md) | Record one finished task, or process selected saved sessions offline | Detailed private conversation records, reported configuration and usage; independent summary checkpoints |
| [Hosted demonstration](https://fbn-demo.vercel.app) | Explore the interface with fictional records | The same web assets, browser-saved fictional edits and a temporary calculation database per request |

The newest work is the **summary skill and offline batch workflow**. Tab **01 / Summary skill** explains extraction and opens task/session JSON as readable evidence in the browser. Choose or drop a file, or use the paste fallback. Content stays in page memory and clears on reset/reload/navigation. The local **02 / Usage enrichment → Session review · local folder** view now opens summary folders and saves session-by-session reviews. Folder sessions remain separate from captured-usage and dashboard totals. This is not an installed native Codex plugin.

Repository: [FLock-io/FBN-demo](https://github.com/FLock-io/FBN-demo), branch `main`. This overview was checked against source and local tests on **22 October 2026**; the recorded hosted address is not evidence that the latest source has been deployed.

## Latest work and current progress

Recent feature commits added detailed conversation capture and offline session summaries. The 22 October reorganization separates maintained Python, web screens, portable skill packaging, grouped tests and historical documentation; earlier commands and browser routes retain compatibility wrappers. The summary skill is version **0.2.0**; the shared parser identifies itself as **fbn-local-5**.

| Area | Implemented | Remaining boundary |
|---|---|---|
| Source collection | Saved and archived Codex records; native-request deduplication; legacy counter differences; partial-record handling; last-good source snapshots | Source-format coverage is partial. No other agent environment adapter or complete retry/delegation history |
| Local enrichment | Category, difficulty, outcome, corrections, reuse, switch reason and 1–10 experience; task splits/links and reviewed follow-up labels | No acceptance event history, repair minutes or later-defect tracking |
| Single-task summaries | Exact chat selection, frozen work range, control-dialogue exclusion, detailed conversation, task narrative, optional feedback, recoverable save and reviewed redacted export | One task in one chat; no dashboard ingestion or receiving service |
| Offline batch summaries | CSV/JSON thread lists or explicit directories; local lookup; stable identities/revisions; unchanged skips; failed-write recovery and source failure isolation | One session may contain multiple tasks. No task segmentation, generative batch account or batch feedback-input flow |
| Conversation interpretation | Visible replies, substantive requests, reaction links, attachment references and recorded tool details; simple classification rules | Rules can miss unfamiliar injected context or misclassify mixed work/control turns. Suggestions are not reviewed feedback |
| Observatory | One dashboard combining saved session analytics, reviewed feedback and a separate captured-task comparison | Personal observations are one participant's evidence. No community aggregation is connected |
| Hosted demo | Fictional fixtures, browser-local saved edits, isolated request calculation and static-asset build | No personal capture, shared collection service or summary upload |
| Packaging | Portable runtime copied from maintained modules, checksum manifest and distributable ZIP | Automated checks are configured; hosted workflow execution is not yet confirmed. `--check` verifies generated runtime, manifest and complete archive contents |

The 25 October extraction update uses **rules-v3**: structured source kinds where available, then recognized context envelopes. Mixed records retain their real requests; ambiguous sections are marked unknown. Private extraction decisions include character ranges, content hashes and source references without duplicating injected bodies. Initial requests use the earliest retained substantive text, or null when none is established. Follow-up intent suggestions still use simple keyword rules and remain unreviewed.

To re-extract **saved batch snapshots** without refreshing source logs:

```bash
python3 scripts/reextract_sessions.py --input-dir data/local/my-batch --output-dir data/local/my-batch-reextracted
```

Use separate input/output directories. The command writes incremented revisions and a private report without creating prior-version copies, and skips an unchanged rerun. Embedded image bytes are omitted; identical command-output fields are stored once with `output_aliases` pointing to the retained field. Original inputs and batch checkpoints remain untouched. Saved text cannot recover missing original messages or metadata; the output explicitly records that limit and retains the original usage ledger. Fresh batch processing uses rules-v3 directly and its existing version-aware checkpoint behavior.

## What to implement next

These are recommendations from the repository walkthrough, not an approved expansion of product scope.

1. **Connect saved summaries to local review and the dashboard.** Add an explicit local importer with schema validation, stable revision handling and visible source coverage. Start with a read-only summary list/detail view. Keep whole-session records separate from reviewed tasks, and prevent imported usage from being added again to the companion's capture of the same work.
2. **Make record contracts explicit before that connection.** Define and test the supported task/session formats, private versus shareable projections, unknown values and revision conflicts. Existing task validation checks required groups and basic identity/serialization; it is not a complete external-input validator. Add a batch preview/export command only if session sharing is needed; today batch redaction is a Python function, not a CLI export workflow.
3. **Use the consolidated structure and repeatable checks.** The organization below is implemented, with command/URL compatibility and one complete check command. The privacy scanner examines tracked files; review and stage new publication files before scanning them.
4. **Align interface language with the latest workflow.** Explain task versus session scope, expose summary capture/import status in the capability map, and use consistent labels for actual data, saved fictional data and the full conceptual preview.
5. **Add broader evidence only when its source exists.** Full configuration snapshots, attempt/retry links, attributable task prices, human active time, acceptance timestamps and other agent environments need additional capture. Receiving uploads, multi-user aggregation and independent proof of the served model remain later work.

The [architecture](docs/architecture.md) describes current owners and contracts. The [original proposal](docs/REPOSITORY_STRUCTURE.md) retains the migration rationale and functional backlog.

## Run the current workflows

Run these commands from the repository root. Python **3.9+** and its standard library are sufficient; no runtime package installation is required. The companion uses macOS/Unix file locking and defaults to the macOS CodexBar application; the standalone summary helpers do not require CodexBar.

### Local companion

```bash
python3 run.py
```

Open [usage enrichment](http://127.0.0.1:8775), [the workflow](http://127.0.0.1:8775/workflow.html), or [the dashboard](http://127.0.0.1:8775/observatory/index.html). Startup imports seven days, then refreshes every 60 seconds. Personal service access is restricted to `127.0.0.1`. Stop with Ctrl+C; use `--port 8777` for another port or `--help` for source settings.

Current package commands: `python3 -m fbn serve` and `python3 -m fbn import --days 7` for a one-shot import. The default CodexBar helper is `/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI`.

Select a session, review its turns, and optionally save task feedback. Split or link work when objectives cross boundaries. **Review / enrich** from a saved-data dashboard returns to the matching task. Refreshing sources retains feedback; unavailable sources retain their last-good data. The companion stores event metadata, not conversation text or tool arguments.

### Single-task summary

Invoke the saved skill directly in an agent conversation:

> Use the skill at `skills/fbn-task-summary/SKILL.md` to summarise the task I just finished. Save locally; I can skip satisfaction feedback.

The skill reviews the work boundary, writes a task account and saves optional feedback separately. See the [fictional prepare → save → preview → export example](skills/fbn-task-summary/README.md#try-the-complete-flow-with-fictional-records) for command-line use. This does not install a global skill or start a background observer.

### Offline session batch

Try the complete workflow using the supplied fictional thread list:

```bash
python3 skills/fbn-task-summary/scripts/fbn_batch_summary.py \
  --input skills/fbn-task-summary/examples/threads.csv \
  --sessions-dir skills/fbn-task-summary/examples/batch-sessions \
  --output-dir data/local/batch-summary-example
```

The first run creates two session summaries, with **150** and **60** tokens; the second session retains its interrupted status. An unchanged rerun skips both without increasing usage. For personal work, supply your private CSV/JSON list and omit `--sessions-dir` to search locally saved/archived Codex records. Links do not download cloud chats. Active/incomplete sessions are deferred; feedback remains unknown. Keep output and redirected run reports private. See the [batch guide](skills/fbn-task-summary/README.md#offline-whole-session-batch-processing).

## Interface and data sources

The four tabs are one application flow, not separate demo generations:

| Tab | Route | Responsibility |
|---|---|---|
| 00 Overall workflow | `/workflow.html` | Explain capture → enrichment → dashboard |
| 01 Summary skill | `/plugin.html` | Explain extraction and read a selected summary JSON locally in the browser |
| 02 Usage enrichment | `/` | Inspect captured sessions and review task boundaries/feedback |
| 03 FBN dashboard | `/observatory/index.html` | Aggregate experience, configuration comparison, usage and feedback |

The two sets of existing query values describe different choices:

| User-facing choice | Companion value | Dashboard value | Feedback storage |
|---|---|---|---|
| Actual personal usage | `mode=actual` | `source=personal` | Local companion database |
| Saved fictional enrichment | `mode=synthetic` | `source=enriched` | Local database; browser storage in the hosted build |
| Full conceptual preview, the dashboard default | No captured dataset required | `source=demo`; legacy `source=community` is an alias | Page memory only |

The hosted build offers fictional data only. A missing personal dataset is never silently replaced by fictional evidence. Legacy dashboard addresses lead to the consolidated page. The default aggregate gives equal weight to relative work-turn activity and the reviewed worked-as-intended score; the weights and individual inputs are visible and adjustable. Activity is not a measure of quality. The task-category comparison uses separately captured task feedback; it is not merged with session-review counts.

## Current repository map

| Location | Responsibility |
|---|---|
| [`fbn/capture/sources.py`](fbn/capture/sources.py), [`fbn/capture/conversation.py`](fbn/capture/conversation.py) | Shared metadata parsing and separate detailed-conversation extraction |
| [`fbn/companion/engine.py`](fbn/companion/engine.py), [`fbn/feedback.py`](fbn/feedback.py) | Companion persistence, task boundaries, reviewed feedback and descriptive metrics |
| [`fbn/summaries/task.py`](fbn/summaries/task.py), [`fbn/summaries/cli.py`](fbn/summaries/cli.py), [`fbn/summaries/state.py`](fbn/summaries/state.py), [`fbn/summaries/batch.py`](fbn/summaries/batch.py) | Task/session records, commands, recovery and private checkpoints |
| [`fbn/companion/server.py`](fbn/companion/server.py), [`fbn/companion/dashboard.py`](fbn/companion/dashboard.py) | Local web routes and dashboard projection |
| [`web/`](web/) | Shared tabs, enrichment interface and incorporated Observatory concepts; `hosted.js` adapts the hosted build |
| [`api/demo.py`](api/demo.py), [`scripts/build_hosted.py`](scripts/build_hosted.py), [`vercel.json`](vercel.json) | Fictional hosted calculation, browser build and deployment configuration |
| [`skills/fbn-task-summary/`](skills/fbn-task-summary/) | Portable instructions, reference and fictional examples; `scripts/fbn/` is generated from `fbn/` |
| [`tests/`](tests/), [`data/fixtures/`](data/fixtures/) | Companion/hosted/privacy/loader checks and fictional companion input |
| `data/local/`, `output/local/` | Ignored private state and verification artifacts; never source fixtures |
| [`docs/`](docs/), [`docs/history/PLAN.md`](docs/history/PLAN.md), [`GOAL_STATE.md`](GOAL_STATE.md) | Evidence/design history, original implementation plan and current checkpoint |

## Repository organization

The proposal is now applied. Source directories describe responsibilities; browser addresses remain unchanged.

```text
FBN-demo/
├── fbn/                       # Maintained Python: capture/, summaries/, companion/
├── web/                       # shared/, workflow/, capabilities/, enrichment/,
│                              # observatory/, adapters/
├── skills/fbn-task-summary/   # Instructions, examples and generated portable runtime
├── api/demo.py                # Thin fictional-hosting entry point
├── tests/                     # capture/, summaries/, companion/, hosted/, privacy/
├── scripts/                   # Build, distribution and complete verification
├── docs/                      # architecture.md, guides/, dated history/
├── data/fixtures/             # Fictional inputs; data/local/ stays ignored
├── dist/fbn-task-summary.zip  # Reproducible portable archive
├── collector/                 # Earlier Python command/import aliases
├── FBN-summary-skill/         # Earlier skill path and command forwarding
└── README.md, AGENTS.md, GOAL_STATE.md, run.py, vercel.json
```

Edit `fbn/` and `web/` for implementation. `skills/fbn-task-summary/scripts/fbn/` and its `fbn_capture/` aliases are generated. The old `collector/` and `FBN-summary-skill/` paths contain only small forwarding files; new documentation uses current paths. [Architecture](docs/architecture.md) explains dependencies, stable browser routes and separate record scopes. [Maintenance](docs/guides/maintenance.md) covers builds, checks and releases.

## Verification

All Python tests now live under `tests/` and are included in standard recursive discovery. Run the complete local verification, including dashboard-loader checks, browser JavaScript syntax, generated-runtime/archive validation and tracked-file privacy:

```bash
python3 scripts/check.py
```

Or run individual checks:

```bash
python3 -m unittest discover -s tests -v
node --test tests/companion/dashboard_preview.test.cjs
python3 scripts/build_skill.py --check
python3 scripts/check_repository_privacy.py
```

The local web-server tests need permission to bind temporary loopback ports. Python runtime needs no third-party packages; development checks also need Node.js. The repository CI workflow runs the same complete command on Python 3.9 and 3.12. Local success does not confirm a hosted CI run or production deployment. Dated results are in [GOAL_STATE.md](GOAL_STATE.md).

When maintained summary code or packaged guides change, run `python3 scripts/build_skill.py`. It synchronizes the portable runtime and writes `dist/fbn-task-summary.zip`. `--check` verifies actual archive members and content, including stale/extra members. Do not hand-edit generated runtime files.

## Data meaning, storage and hosting

- The companion exports `fbn-summary-1`; the single-task helper saves `fbn-task-summary-1`; batch output is `fbn-session-summary-1`. These formats have different scope and are not interchangeable imports. See [record formats and limits](skills/fbn-task-summary/references/record-and-limits.md).
- Detailed summary files can contain prompts, replies and tool details. Private single-task and batch checkpoints are separate (`.fbn-state.sqlite3` and `.fbn-batch-state.sqlite3`); neither is the companion's `fbn.sqlite3`. Task export writes only the reviewed allowlist. Batch processing saves private records and has no export/upload command.
- Native usage and CodexBar totals are views of overlapping activity; never add them together. Aggregate estimated cost is not an attributable task price. Unknown outcomes, missing resources and incomplete active periods remain explicit. Completion is not user acceptance; follow-ups are not automatically corrections.
- The privacy scanner covers tracked working files and embedded archives, not arbitrary untracked files or historical commits; stage intended new files before the final publication check. Private source specifications belong in ignored `specification/` or `data/local/`. Keep personal source records out of fixtures and releases.
- The recorded hosted preview is [fbn-demo.vercel.app](https://fbn-demo.vercel.app). `scripts/build_hosted.py` copies browser assets to ignored `public/` and injects the fictional adapter. `api/demo.py` rebuilds each visitor's fictional state in temporary storage; it does not collect personal sessions. `.vercelignore` controls upload exclusions separately from `.gitignore`.
- The repository documents manual deployment, rather than automatic deployment on push. For an authorized release, build with `python3 scripts/build_hosted.py`, run the hosted tests, inspect the linked project with `vercel project inspect --non-interactive`, then use `vercel deploy --prod --yes`. Link the authorized team/project first if the clone is not linked.

## Documentation guide

- [GOAL_STATE.md](GOAL_STATE.md): current board, verification and next functional slice.
- [Architecture](docs/architecture.md): implemented ownership, dependencies, record formats and packaging.
- [Local workflows](docs/guides/usage.md) and [maintenance](docs/guides/maintenance.md): operation, compatibility, builds and fictional hosted releases.
- [Skill guide](skills/fbn-task-summary/README.md) and [record reference](skills/fbn-task-summary/references/record-and-limits.md): task/batch commands and evidence limits.
- [AGENTS.md](AGENTS.md): working instructions for contributors and agents.
- [Structure rationale](docs/REPOSITORY_STRUCTURE.md): accepted proposal, migration record and remaining implementation priorities.
- [Original plan](docs/history/PLAN.md), [verification history](docs/history/VERIFICATION.md) and [source notes](docs/history/SOURCE_NOTES.md): dated evidence; older paths and version claims describe their original observations.

## Local batch review

On the main local companion (`http://127.0.0.1:8775/`), choose **Session review · local folder**. Browse or paste a folder, read each session, answer Yes/No for use, Positive/Neutral/Negative for satisfaction, and 1–5 for whether it worked, then save and advance. This is a native view in Usage enrichment, using the same review files as the standalone page. On the hosted site, choose a folder through the browser and download review results before closing. To resume, place that review file in the summary folder and select the folder again; no file contents are uploaded. The selected folder is remembered for reload in the current browser session. Local files are read by the local companion; they are not uploaded to the hosted demonstration.

Run from this repository to review a folder of saved summaries:

```bash
python3 scripts/review_batch.py
```

Open `http://127.0.0.1:8786`. The local HTML page shows each session's request, recorded outputs, expandable conversation and full JSON. Answer **Will I use this result?**, **Was I happy with the work?**, and **Did the result actually work? (1–5)**, then choose **Save & next unreviewed**. Previous/next and the session selector let you revisit answers. Reload resumes at the first unreviewed file.

Each save atomically updates `batch-review-result.json` inside the selected folder. This separate review file records the summary filename, identity, revision, content hash, review time and three answers. Source summaries remain unchanged. These session reviews are separate from companion task feedback and its 1–10 experience score. The page supports a result download; the local server must be running to write to the folder. Use another folder argument or `--port` to change the batch or listening port. Only supported summary files enter the queue; comparison and extraction reports are excluded.

The default batch is `data/local/batch-summary-sample-test-v3-20261026`. Use **Browse folders…** to navigate local folders and **Use this folder** to open one, or paste a folder path and click **Load folder**. Folder switches keep their review results separate; concurrent tabs retain their own batch selection. Unsaved answers require confirmation before switching. Reload opens the server default batch.
