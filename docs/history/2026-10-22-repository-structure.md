# Repository structure and implementation review

## Glossary

- FBN: FLock Benchmark Network. `FBN-demo` is this repository; the enclosing workspace also contains earlier concepts and private examples.
- Task / session: one user objective / a saved conversation that may contain several objectives.
- Companion: the local usage collector and enrichment app. Observatory: its six task/model exploration views.
- Skill: instructions and supporting tools distributed as `fbn-task-summary`.
- Maintained source: the single implementation contributors edit. Generated runtime: a copy built for standalone skill distribution.
- Adapter: code translating a source or deployment environment into a shared interface.
- Schema: a record format and its validation rules. Projection: selected fields derived from a source record.
- Provenance: where a value came from and whether it was observed, derived, suggested or reviewed.
- API / CLI / CI: web interface / command-line interface / automated checks run for repository changes.
- JSON / JSONL / CSV / ZIP: structured records / one JSON record per line / comma-separated table / distribution archive.
- Checkpoint: private state for stable identities, revisions and recovery. SQLite: the database format used here.
- Idempotent import: repeating the same import does not duplicate records or usage.
- Vercel: the hosting platform whose `api/demo.py` entry point serves fictional calculations.

Reviewed and accepted **22 October 2026**. The organization stages below are now implemented. The pre-migration assessment and path mapping are retained for context; [architecture.md](architecture.md) describes the current implementation. Functional summary import and the other backlog items remain unimplemented.

## Assessment

The repository has accumulated several delivery surfaces, but it does not need a separate application for every demo run. The code already supports three related uses: live local metadata review, standalone detailed summaries, and a fictional hosted demonstration. Preserve that shared implementation and give its responsibilities explicit owners.

The highest-value functional gap is the missing connection from saved task/session summaries into local review and dashboard views. Moving directories alone will not close it. Keep that feature separate from the organization change so failures can be traced to either behavior or paths.

## Pre-migration assessment and data flow

```mermaid
flowchart LR
    Logs[Saved Codex records] --> Parser[Shared metadata parser]
    Bar[CodexBar aggregates] --> Engine[Companion engine]
    Parser --> Engine
    Engine --> DB[Private companion SQLite]
    DB --> Projection[Dashboard projection]
    Projection --> Web[Shared web interface]
    Logs --> Content[Detailed conversation extraction]
    Parser --> Summary[Task and session summaries]
    Content --> Summary
    Summary --> Files[Private JSON and separate checkpoints]
    Files -. Proposed local import .-> DB
    Fixture[Fictional fixture and browser edits] --> Hosted[Temporary hosted engine]
    Hosted --> Web
```

| Current owner | Evidence in code | Design implication |
|---|---|---|
| Parsing and content extraction | `collector/sources.py`, `collector/conversation.py` | Shared capture code belongs outside the companion's persistence layer. Conversation bodies are retained by summary extraction, not the companion database |
| Companion state and metrics | `collector/engine.py`, `collector/feedback.py` | Keep boundaries, links and reviewed feedback together; the hosted adapter reuses this behavior |
| Dashboard projection and local transport | `collector/observatory.py`, `collector/server.py` | `/api/observatory` consumes companion data; it has no summary-file reader |
| Task/session workflows | `collector/task_summary*.py`, `collector/skill_state.py`, `collector/batch_summary.py` | Task and session scopes need distinct contracts and independent checkpoint semantics |
| Browser surfaces | `app/`, especially `modes.js`, `hosted.js` and `observatory/assets/dashboard.js` | One web tree can support several data adapters without duplicating whole demos |
| Portable distribution | `FBN-summary-skill/scripts/build_bundle.py` | Seven maintained modules are copied into `scripts/fbn_capture/`; this is intentional distribution duplication, not a second implementation |
| Verification | Root `tests/` and `FBN-summary-skill/tests/` | Both suites must be visible from the main developer instructions and eventual automated checks |

The original concept gallery outside this Git repository is reference material. The incorporated `app/observatory/` pages are the maintained application copy; ordinary development must not depend on sibling workspace folders.

## Problems addressed by the reorganization

1. **Names reflect successive experiments.** `collector/` now owns much more than collection, including rich task records, offline batches and skill state. `app/app.js` sits beside `app/observatory/assets/app.js`, although they render different surfaces.
2. **Source, generated files and releases share a folder.** The skill contains instructions, tests, generated modules and a committed ZIP. Readers need to know which files to edit and which to rebuild.
3. **Current status competes with historical plans.** The root plan, checkpoint, source notes, verification notes and dated build plans each retain earlier completion/version statements. Their history is useful but should not be mistaken for a single current checklist.
4. **Two source vocabularies describe three experiences.** `mode=actual|synthetic` selects companion data; `source=demo|personal|enriched` selects the dashboard experience. The default full preview and saved fictional enrichment are both demonstrations with different persistence.
5. **The latest workflow is disconnected from the visual product.** Rich files can be created, but no importer, summary review page or dashboard join exists. Adding another demo folder would deepen that split.

## Implemented target layout

Use one repository, one maintained Python package, one web source tree and one skill package. A root-level `fbn/` package preserves direct Python execution without introducing an installation step merely to move code.

```text
FBN-demo/
├── README.md                         # Purpose, progress, runnable entry points
├── AGENTS.md                         # Contributor/agent instructions
├── GOAL_STATE.md                     # Short current board and next action
├── run.py                            # Compatibility launcher for local companion
├── fbn/
│   ├── __init__.py
│   ├── __main__.py                   # Command dispatch; lazy runtime imports
│   ├── feedback.py                   # Shared reviewed-feedback validation
│   ├── capture/
│   │   ├── sources.py                # Metadata parser and CodexBar adapter initially
│   │   └── conversation.py           # Detailed extraction and classification rules
│   ├── summaries/
│   │   ├── task.py                   # Task record, projection and validation
│   │   ├── batch.py                  # Whole-session workflow and its checkpoint
│   │   ├── state.py                  # Single-task journal and atomic writes
│   │   └── cli.py                    # Task commands; batch keeps its module entry
│   └── companion/
│       ├── engine.py                 # Existing persistence and enrichment behavior
│       ├── server.py                 # Local routes and explicit static-path mapping
│       └── dashboard.py              # Allowlisted dashboard projection
├── web/
│   ├── shared/                      # Navigation, shared styling and browser helpers
│   ├── workflow/                    # Overall workflow explanation
│   ├── capabilities/                # Current plugin capability map
│   ├── enrichment/                  # Tracking and feedback interface
│   ├── observatory/                 # Six views, preview and saved-data renderers
│   └── adapters/hosted.js            # Fictional hosted transport/storage
├── api/demo.py                       # Deployment-specific entry point stays here
├── skills/fbn-task-summary/
│   ├── SKILL.md, README.md, agents/
│   ├── references/, examples/
│   ├── bundle-manifest.json
│   └── scripts/                     # Small launchers plus generated fbn/ runtime
├── scripts/                          # Hosted build, skill build and privacy checks
├── tests/
│   ├── capture/
│   ├── summaries/
│   ├── companion/
│   ├── hosted/
│   └── privacy/
├── docs/
│   ├── REPOSITORY_STRUCTURE.md       # Accepted proposal and migration record
│   ├── architecture.md              # Implemented dependencies and record contracts
│   ├── guides/                      # Companion use, deployment and maintenance
│   └── history/                     # Dated design/evidence, including original plan
├── data/
│   ├── fixtures/demo.json            # Fictional companion source
│   └── local/                       # Ignored private records and checkpoints
├── output/local/                     # Ignored private verification artifacts
├── dist/                             # Built archives; generated/release artifacts
└── vercel.json, .gitignore, .vercelignore, requirements.txt
```

The mapped `fbn/` names and responsibility boundaries are implemented. `engine.py` was kept intact during the move. Splitting its storage and aggregation is justified later by import work, rather than by line count alone.

### Mapping and dependency rules

| Today | Proposed destination | Migration requirement |
|---|---|---|
| `collector/sources.py`, `conversation.py` | `fbn/capture/` | Rewrite imports; preserve parser versions, counting and classification behavior |
| `collector/task_summary.py`, `task_summary_cli.py`, `skill_state.py`, `batch_summary.py` | `fbn/summaries/` | Preserve commands, schemas, stable identities, revisions, checkpoint names and recovery |
| `collector/feedback.py` | `fbn/feedback.py` | Share validation across companion and summaries; avoid importing the web service |
| `collector/engine.py`, `server.py`, `observatory.py` | `fbn/companion/` | Update fixture/static paths, `run.py` and hosted imports; leave private database formats alone |
| `app/` | `web/` by surface | Explicitly preserve `/`, `/workflow.html`, `/plugin.html`, `/observatory/*`, existing query values and asset URLs |
| `FBN-summary-skill/` | `skills/fbn-task-summary/` | Keep portable instructions/examples; generate the same package hierarchy under `scripts/fbn/` with only required modules |
| Skill-local `scripts/build_bundle.py` | Root `scripts/build_skill.py` | Repository builds the artifact; extracted skill execution must not depend on repository paths |
| Both test locations | Root `tests/` by responsibility | Keep standalone extracted-bundle checks; add one runner that discovers all nested groups |
| Skill-local `dist/` | Root `dist/` | Rebuild from an explicit file list, compare archive members to sources and document release delivery before removing the committed ZIP |
| `PLAN.md`, dated designs and evidence | `docs/history/` | Preserve content and dates, repair references, and update `AGENTS.md` before removing its required root plan |

The capture and summary packages must import without initializing the companion database, macOS file locks, a web server, CodexBar or a model client. The current standalone path has this property; preserve it when moving modules. The hosted adapter may use the companion engine with fictional inputs, but must never invoke collection.

Keep generated runtime clearly marked and verified against maintained source. Initially retaining its generated files in the skill folder keeps direct-path use possible from a fresh checkout. Eliminate hand-maintained duplication; moving all generated files out of version control is a separate packaging choice, not a prerequisite.

Private data and distribution outputs have different owners. Do not move or rewrite personal databases, source logs, summary checkpoints or local mappings during directory cleanup. Existing cross-chat links and feedback refer to stored identities, which folder names must not redefine.

## Completed organization stages

| Stage | Concrete change | Completion check |
|---|---|---|
| Complete — documentation | Rewrite the main README and publish this proposal; keep running paths intact | Links resolve, current/proposed statements are distinct, no runtime files moved |
| Complete — shared Python ownership | Move maintained modules into `fbn/`; adapt imports and builders; temporarily keep thin old command wrappers | Existing task/batch commands, `run.py`, fixtures and extracted archive pass; no private state migration |
| Complete — web ownership | Move one surface at a time; update local static mapping and hosted build together | Four tabs, six views, source/date links, feedback round-trip and hosted isolation still work at existing URLs |
| Complete — tests and distribution | Group tests, add one complete runner and CI, move archive output, verify generated source and archive contents | All suites are discovered; extraction works from an unrelated directory; stale/missing/extra archive members fail a check |
| Complete — documentation history | Add implemented architecture and focused guides; move original plan/evidence to history; repair instruction and guide references | README is the entry point, GOAL_STATE is the current board, historical claims carry dates |

Each stage should be a reviewable change. Keep functional summary import out of file-move commits. Remove compatibility wrappers only after documented commands and packaged invocation paths have migrated.

## Functional implementation priorities

| Priority | Work to implement | Smallest useful result and acceptance evidence |
|---|---|---|
| Next | Local summary ingestion and inspection | Explicitly select a local task/session JSON file; validate it; show scope, revision, configuration, usage, coverage and detailed content locally. Rerun imports without duplicate rows; an older revision cannot overwrite a newer one |
| Next | Record contracts and identity joins | Define separate contracts for companion exports, task summaries and session summaries, including private versus redacted fields. Preserve provenance; reject invalid formats. Track cross-source mappings privately so the same work is not counted once from logs and again from import |
| Next | Reviewed task projection from imports | Feed valid task records into existing enrichment/dashboard views without replacing saved user feedback. List whole-session records separately until task boundaries are established; never treat every session as one task. A revised import must not silently overwrite reviewed boundaries |
| Supporting | Repeatable build/publication checks | Run both current test groups, dashboard-loader checks, bundle synchronization, archive-member comparison and privacy review of all proposed release files. Archive/runtime checks and a unified runner are now implemented. The privacy scanner still requires intended new files to be staged; it does not scan arbitrary untracked files |
| Supporting | Consistent source/scope labels | Use the same actual/fictional/preview wording throughout; describe the capability map accurately; show whether a record came from companion capture or a saved summary |
| Later, if needed | Session sharing | Add reviewed batch preview/export around `session_share_projection`; keep its session scope and content exclusions. No existing CLI batch-export workflow should be implied |
| Later, explicit product scope | Richer interpretation and evidence | Reviewed session segmentation, generative batch accounts, complete attempt/configuration links, artifact/check events, acceptance history, active/repair time and attributable billing need dedicated input and tests |
| Later, explicit product scope | Receiving service and other environments | Consented uploads, participant isolation, aggregation and other agent adapters. The current hosted calculation endpoint is fictional and is not a receiving service |

Start the importer with supported record versions and a local read-only view. Add the task join only after the validation and duplicate-usage rules are established. The format name alone does not distinguish detailed private task content from its redacted task projection, so the importer must validate content and declared coverage rather than assuming every field exists.

## Original review evidence, before migration

Source inspection covered command dispatch, parser/content handling, feedback/state, task/session projections, companion routes, dashboard loading, hosted transport/build, packaging, tests and the dated progress documents.

- 31 root Python tests passed: 17 core, 5 local web-server, 4 hosted and 5 privacy checks. The local web-server checks required loopback socket access.
- 62 skill tests passed: 28 single-task, 8 conversation and 26 batch checks. The extracted-distribution case is part of the batch suite.
- 23 JavaScript loader checks passed; these simulate the dashboard environment rather than exercising a full browser.
- Bundle synchronization passed; the tracked-file/archive privacy scan checked 86 files with zero findings before the documentation edits.
- A separate fictional CSV-list batch run created two summaries (150 and 60 tokens, including an interrupted session); rerun reported two unchanged records.

The original documentation audit did not refresh live personal sources, operate the hosted site, rerun a visual browser walkthrough or move directories. The subsequent reorganization is described in [the current checkpoint](../GOAL_STATE.md). Earlier source-health and deployment claims remain dated historical observations. The unrelated untracked research brief is outside this organization change and remains local.
