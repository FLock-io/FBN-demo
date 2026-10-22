# FBN demo

## Glossary

- Skill: reusable agent instructions and supporting tools loaded into the current conversation.
- Task fingerprint: configuration and usage evidence for one user objective, retained separately.
- Session: one saved Codex conversation, potentially containing multiple tasks.
- Batch processing: one command processing multiple selected session files.
- Deeplink: a `codex://threads/<thread-id>` link identifying one Codex conversation.
- CSV: a text table with comma-separated columns, used alongside JSON for lists of thread links.
- Incremental checkpoint: private state used to skip unchanged sources and revise changed summaries.

- Hosted demo: the deployed website using fictional sessions, with each visitor's edits saved in their browser.
- Vercel: the hosting service for the public demo.
- Production URL: a stable project address that stays the same across deployments.

- Conceptual preview: the full intended interface and interactions, demonstrated with illustrative data even when capture is unavailable.

- FBN: FLock Benchmark Network, the initiative this prototype explores.
- Codex: the agent environment whose local usage is captured here.
- CodexBar: the open-source application that collects AI account usage and local token-cost history.
- Companion: a local collector and browser interface alongside Codex.
- Observatory: the model-quality dashboard incorporating the six earlier FBN concepts.
- Product mode: either usage tracking and enrichment, or the model dashboard; data source is a separate choice.
- Product tab: one of the four numbered sections, from overall workflow (00) to FBN dashboard (03).
- Experience score: an optional 1–10 task rating, separate from outcome and willingness to reuse.
- Capability map: an inventory showing which dashboard inputs exist and which require feedback or further work.
- Proof of concept: a small working demonstration used to learn whether an approach is useful.
- SQLite: the local database format used to persist records and feedback.
- JSON: structured text data used by the local interface and export.
- CLI: the command-line executable and options used to start or import data.
- Native request record: a Codex token-usage entry with a request identity.
- Token: a unit of model input or output processing.
- Git: the source version tracking tool used by this repository.
- ZIP: a file format that packages multiple files into one archive.

## Purpose

The current follow-up is the implemented [FBN task-summary skill](FBN-summary-skill/README.md), saved in `FBN-summary-skill/`. Version 0.2.0 captures detailed task conversation by default, alongside reported setup and usage: prompts, visible replies, reaction links, attachment references and recorded tool details. Simple rules remove recognized injected context, classify messages and suggest intent. The summary skill's own invocation/review/sharing dialogue is excluded by default. The active agent writes a task account from that captured work; optional outcome/experience feedback stays separate. Detailed records stay private locally; redacted file export omits their content. Receiving uploads and interpreting submitted summaries are future work. The [follow-up plan](docs/2026-10-19-fbn-task-fingerprint-skill-build-plan.md) records the earlier design and evidence limits.

The skill also supports [offline session batch processing](FBN-summary-skill/README.md#offline-whole-session-batch-processing): `python3 FBN-summary-skill/scripts/fbn_batch_summary.py --input threads.csv --output-dir /path/to/private/summaries`. CSV or JSON lists of Codex thread deeplinks are the preferred input; lookup uses local saved and archived sessions. Explicit directory mode remains available with `--sessions-dir`. It saves detailed private JSON per session with explicit multiple-task scope and updates changed sources using a separate checkpoint. Acceptance remains unknown; the account uses local recorded extracts and rules without model calls.

One local FBN demo connects capture, task enrichment, and model-quality exploration through four ordered tabs:

- **00 - Overall workflow** at `/workflow.html`: a three-step chart connecting plugin capture → usage enrichment → FBN dashboard.
- **01 - FBN - plugin component** at `/plugin.html`: an interactive capability map of current capture, Usage enrichment, and further integrations required by the dashboard.
- **02 Usage enrichment** at `/`: CodexBar and Codex session capture, task review, category, difficulty, outcome, corrections, reuse preference, and optional experience score.
- **03 FBN dashboard** at `/observatory/index.html`: FLock Observatory overview plus Task Atlas, Interaction Lens, Value Frontier, Comparison Lab, Enrichment Companion, and Community Experience.

The dashboard opens the full conceptual preview by default, with illustrative data supporting every original feature. Its optional saved-data views read the same enrichment as tab 02. Feedback, reviewed boundaries, cross-chat links, correction labels, ratings, and collector offsets persist in local SQLite storage. Native plugin packaging remains a later extension.

Private GitHub repository: [FLock-io/FBN-demo](https://github.com/FLock-io/FBN-demo), using branch `main`. Private usage data, feedback, databases and local screenshots are excluded through `.gitignore`.

## Start here

- [PLAN.md](PLAN.md): captured intent, first-build scope, implementation slices, data rules, and completion walkthrough.
- [AGENTS.md](AGENTS.md): rapid development and repository maintenance instructions.
- [GOAL_STATE.md](GOAL_STATE.md): short task board, current evidence, and exact next action.
- [docs/SOURCE_NOTES.md](docs/SOURCE_NOTES.md): checked local capabilities and source links.

All commands below run from the root of your repository clone.

## Run

Python 3.9 or later is sufficient; the application uses the standard library and needs no package installation. From the root of a repository clone, run:

```bash
python3 run.py
```

Open [the overall workflow](http://127.0.0.1:8775/workflow.html), [usage enrichment](http://127.0.0.1:8775), or [the FBN dashboard](http://127.0.0.1:8775/observatory/index.html). The four top tabs appear in 00–03 order on every page. Startup imports the last seven days and refreshes every 60 seconds. The first source capture runs in the background; last-good data appears immediately on later starts. Stop with Ctrl+C. Choose another local port with `--port 8777` if needed.

From the repository directory, the equivalent command is `python3 -m collector serve`. A one-shot import is `python3 -m collector import --days 7`. The helper defaults to `/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI`; no system installation or symlink is needed. Optional local CLI settings are listed by `python3 run.py --help`.

## Use

1. Select **Actual personal usage**, dates, and a project. **Apply window** imports the selected period. Account quota and CodexBar's rolling cost report keep their own scope and timestamps.
2. In **Companion**, select a session to inspect turn-level reported model/effort, tokens, permissions, system state, and observed tool-call counts. Older chats can appear when they had activity during the chosen period.
3. Optionally label category, difficulty, outcome, corrections, reuse preference, switch reason, and overall experience (1–10). Leave unknown answers blank or unknown. Save survives reload and restart.
4. Split at a later turn to separate objectives. Link a segment to an existing task to connect work across chats. Linked task feedback is shared with the selected target; unlink restores the segment's own saved feedback. Removing a boundary keeps its previous feedback stored for a future split.
5. **Task Atlas** shows category/configuration groups, known-outcome coverage, confirmed low-repair acceptance, correction counts, and reuse feedback. Mixed configurations stay separate. A linked task retains its captured members when a project is filtered.
6. **Interaction Lens** filters observed events. Review a follow-up as correction, clarification, new requirement, exploration, or unknown. Text and tool arguments are not shown or stored by the collector.
7. **Refresh sources** catches new complete records without replacing feedback. Expand source health to inspect stale/unavailable data, capture times, and token comparison. A failed source preserves its last-good snapshot while healthy sources continue.
8. **Export summary** downloads an allowlisted JSON summary excluding identities, paths, conversation text, and tool arguments. **Synthetic demonstration** shows visibly fictional examples with separate feedback, suitable for a demonstration without personal records.

## Switch to the model dashboard

The top **03 FBN dashboard** link opens the complete conceptual preview by default. All six original concept pages and their interactions remain available, regardless of whether captured data exists. The Community Experience preview includes score bubbles, the full model-by-effort matrix, rating distributions, time/category filters, task outcome and correction/reuse metrics, and the complete rating form.

The **Dashboard view** selector offers:

| View | What it shows |
|---|---|
| Conceptual preview · full features | The full original concepts using illustrative cohorts; entered feedback is page-only |
| My enriched usage · saved data | Actual locally captured tasks and saved feedback; one participant |
| Saved enrichment demo · fictional | Fictional captured sessions using the persistent task-feedback pipeline |

`source=demo` opens the full preview; old `source=community` links are aliases. `source=personal` and `source=enriched` explicitly select saved actual and fictional enrichment. Missing collected values do not restrict the conceptual preview. Preview fixtures use illustrative time periods; global capture date controls apply only to saved-data views.

The six pages are served from `app/observatory/`; `../conceptual-design/` remains unchanged. Saved-data category, outcome, correction, and rating feedback flows from tab 02 into the model views; **Review / enrich** returns to the correct task. All four top tabs retain source/date context. **Apply / refresh**, reopening a saved-data dashboard, or switching pages reads current enrichment.


## Trace the plugin's evidence

Tab **01** groups signals into current automatic capture, user enrichment, and further integrations. Choose any of the six dashboard views to see its required inputs; open an item for field names, scope and limits. The page distinguishes working enrichment from proposed additions such as acceptance time, repair minutes and later-defect follow-up. It also separates wiring existing CodexBar project breakdowns from creating new app/harness capture.

The connected-source section reads actual collector health without exposing usage values or conversation content. It is separate from the dashboard's selected personal or fictional dataset. Source support is not a claim of complete coverage for every record. The optional indicator table records the earlier quality-measure proposals; it does not publish live benchmark scores or enable the planned capture.

## What the numbers mean

CodexBar provides aggregate token and estimated-cost history. Its installed JSON payload exposes daily/model/project data but no individual session rows, so the direct log adapter supplies session-level detail. These are two views of the same usage and are never added together. Estimated cost is a list-price equivalent; some model usage may be unpriced. Session/task costs remain unavailable rather than receiving proportional allocations.

Native request records are deduplicated; legacy cumulative counters are differenced. Missing records, counter resets, and conflicts remain coverage notes. Current-day and active-session data is incomplete. Independent source snapshots can temporarily differ while work continues; the CodexBar bucket timezone is not exposed in this payload.

System completion is not acceptance. Task outcomes remain unknown until feedback is entered. Automated-review usage stays visible in captured token totals and is excluded from user-task quality metrics by default. Tool names are observed top-level calls; nested operations and the complete enabled plugin/skill inventory are not inferred from arguments. Human active time, manual repair time, and served-model attestation are unavailable.

## Local storage and verification

Private state lives under ignored `data/local/`: database, local identifiers, file offsets, and source snapshots. The server binds to `127.0.0.1`; browser requests cannot select arbitrary source files. The original gallery in `../conceptual-design/` remains unchanged.

Run focused checks from this repository:

```bash
python3 -m unittest discover -s tests -v
node --test tests/dashboard_preview.test.cjs
node --check app/app.js
node --check app/plugin.js
node --check app/observatory/assets/dashboard.js
node --check app/observatory/assets/personal.js
```

The HTTP checks use temporary loopback ports. [Verification notes](docs/VERIFICATION.md) describe the checked real-data and browser flows. Personal verification outputs and screenshots belong in ignored `output/local/`.

## Repository privacy check

Before publishing, run `python3 scripts/check_repository_privacy.py`. It checks tracked working files and embedded ZIP contents for personal home paths, email addresses, private hosting and conversation identifiers, common credential formats, and private configuration/state files. Findings show locations and categories without printing matched values. Review any flagged binary manually; pattern checks cannot establish that arbitrary content is safe to share.

Private source specifications and local installers belong in ignored `specification/` or `data/local/`. Keep published instructions relative to the repository, and rebuild the skill archive after editing its guide. This check covers current working files; historical Git commits require a separate review and history rewrite to remove earlier disclosures.

## Hosted deployment

Production: [fbn-demo.vercel.app](https://fbn-demo.vercel.app). Start at the [overall workflow](https://fbn-demo.vercel.app/workflow.html) or the [dashboard overview](https://fbn-demo.vercel.app/observatory/index.html). This production domain stays the same on future deployments.

The Vercel project is `fbn-demo`. Select your authorized team when linking your clone with `vercel link`. Hosting is explicitly authorized for this fictional demo. The local application continues to capture actual usage independently.

All four tabs and all six full concept pages remain available. `scripts/build_hosted.py` copies only browser assets into ignored `public/` and injects `app/hosted.js`; it does not alter the local HTML. The hosted adapter forces fictional mode and stores enrichment, boundaries, links and reviewed labels in browser storage. Those edits accompany requests to `api/demo.py` for calculation with the existing engine, in a temporary directory discarded after each request. Visitors do not share a server database. Actual personal capture is not available on the hosted site.

`.vercelignore` excludes local records, databases, environment files, output, credentials, tests, documentation and user specification files from deployment uploads. No CodexBar executable or account credentials are deployed. The complete conceptual preview does not depend on the function or on having captured data.

Build/check and update the linked production project from this repository:

```bash
python3 scripts/build_hosted.py
python3 -m unittest discover -s tests -p test_hosted.py -v
vercel project inspect --non-interactive
vercel deploy --prod --yes
```

Reset demo edits in the hosted banner clears this browser's fictional feedback and task edits. Original concept feedback remains page-only. Future code updates require another production deployment; Git auto-deployment is not configured by this change.
