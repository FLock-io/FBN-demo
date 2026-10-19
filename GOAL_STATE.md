# FBN demo checkpoint and task board

## Glossary

- Skill: reusable agent instructions and supporting files using the host's existing tools and permissions.
- Task fingerprint: configuration and usage evidence for one user objective, retained separately.

- Hosted demo: the Vercel website using fictional sessions and browser-saved visitor feedback.

- Conceptual preview: the full intended interface and interactions, demonstrated with illustrative data even when capture is unavailable.

- FBN: FLock Benchmark Network.
- Slice: one small working user flow.
- CodexBar: the installed usage monitor used as a capture source.
- JSON / JSONL: structured text data / one structured record per line.
- SQLite: the persistent local database for metadata, offsets, and feedback.
- Checkpoint: current verified state and next action.
- Synthetic: fictional examples, separate from personal records.
- Observatory: the model dashboard incorporating six FBN concept views.
- Product mode: usage tracking and enrichment, or model dashboard.
- Product tab: one numbered section in the shared 00–03 navigation.
- Capability map: current capture, reviewed feedback and further integrations linked to dashboard needs.
- Experience score: optional 1–10 task feedback, separate from outcome and reuse.
- Offset: the saved position in a source file from which import resumes.
- Native request: a recorded model request with an identity and usage counts.
- Provider attestation: evidence signed by a provider about the model that served a request.
- Loopback: a network address that stays on this computer.
- Git: the repository's source version tracking tool.

Updated: 19 October 2026, Asia/Shanghai. Skill verification is current; earlier companion observations are historical unless explicitly rechecked below.

## Current state

The [one-task fingerprint skill](FBN-summary-skill/README.md) is implemented in `FBN-summary-skill/`, including a standalone Python helper, explicit-invocation metadata, examples, tests, usage instructions and portable archive. It captures/reviews one task, retains optional feedback and saves/exports locally. Receiving and interpreting submitted summaries remain future work. User-level installation and deployment were not changed.

Implementation slices 1–4 and the integrated dashboard work end to end. Four tabs appear in 00–03 order: Overall workflow (`/workflow.html`), FBN plugin capability map (`/plugin.html`), Usage enrichment (`/`), and FBN dashboard (`/observatory/index.html`). The local server is at `http://127.0.0.1:8775`; the full Community Experience conceptual preview is available. The private GitHub origin is `https://github.com/FLock-io/FBN-demo.git`, with source branch `main`. Local personal data is excluded; the user has now authorized a permanent Vercel deployment using fictional data only.

Startup from any directory:

```bash
python3 /Users/yifanxie/playground/flock/FLock-Benchmark-Network/FBN-demo/run.py
```

Python 3.9+ and its standard library are sufficient. Startup resumes the ignored `data/local/fbn.sqlite3` database, imports seven days by default, and refreshes every 60 seconds. The manual date-window control imports other selected periods. CodexBar cost keeps its own reported rolling scope.

## Board

| Status | Task | Working evidence |
|---|---|---|
| Verified | One-task fingerprint skill | 28 behavior tests; extracted Python 3.9.6 flow; one real draft reconciled against 17 native records; direct-path use and local export |
| Verified | Slice 1: actual source-to-screen | Real sessions, per-turn configurations/tokens, CodexBar quota/cost, source cards |
| Verified | Slice 2: persistent feedback | Category/outcome/corrections/reuse, split/link/unlink, saved intent labels |
| Verified | Slice 3: personal views | Companion, Atlas, Lens; project/category/difficulty/event filters |
| Verified | Slice 4: ongoing capture | Offset resume, no duplicate usage, atomic database updates, last-good source states, redacted download, synthetic mode |
| Later | Native host plugin packaging | Explicitly deferred by the goal objective |
| Verified | Two switchable modes | Shared top navigation, matching source/dates, restored tracking selection, exact task links |
| Verified | Four ordered product tabs | 00 workflow chart, 01 plugin capability map, 02 enrichment and 03 dashboard; context carried through navigation |
| Verified | Capture-to-dashboard capability map | Six dashboard dependency views, expandable signal scopes, planned enrichment and integrations, actual source-health reads |
| Verified | Private GitHub origin | FLock-io/FBN-demo; private visibility; actual usage, feedback, databases and screenshots excluded |
| Verified | Integrated Observatory | Overview + all six concepts; personal, saved fictional, and community-preview sources |
| Verified | Shared enrichment | Task feedback and 1–10 rating appear in model views; dashboard writes return to the same task |
| Later | Multi-user community collection | Community preview remains fictional; local ratings represent one participant |

## Completion evidence

- Skill verification, 19 October: 28 focused behavior tests, skill metadata validation and canonical/bundle checksum checks passed. The portable archive completed prepare/save/preview/export from an unrelated directory on Python 3.9.6. Feedback for the real-task comparison remained unknown.
- Shared parser/feedback and demo regression checks, 19 October: all 26 existing tests passed (five HTTP tests required loopback binding permission). The workflow and skill card rendered without console errors or horizontal overflow; the isolated fictional-data server was stopped. Source logs and the original concept gallery were not modified.

- `python3 -m unittest discover -s tests -v`: 22 focused tests passed, including two-mode routes, shared enrichment, ratings validation, mixed/excluded tasks, and private-field exclusion.
- JavaScript syntax checks passed for tracking, shared navigation, bootstrap, personal model views, and the incorporated concept scripts.
- The absolute startup command was exercised from `/private/tmp`.
- Actual recent sessions rendered in the Codex in-app browser; all three source cards were healthy at the final check.
- Two completed-session token totals independently matched native request records. The unfiltered captured aggregate matched CodexBar at a checked snapshot. Numeric personal evidence is in ignored `output/local/token-verification.json`.
- Synthetic feedback, task boundaries, cross-chat links, and an interaction label survived page reload and an actual process stop/start. Real outcomes were left unknown rather than assigned test answers.
- Unchanged and appended source imports, trailing-line recovery, file replacement, and feedback retention passed focused checks.
- A temporary second server showed real sessions refreshing while a missing helper made saved CodexBar cost/quota values visibly stale; that verification server was stopped.
- The actual browser export downloaded, and its JSON passed checks excluding identities, paths, raw IDs, text, and arguments. Copy: ignored `output/local/browser-export.json`.
- Companion, Atlas, and Lens had no page-level horizontal overflow in the checked narrow browser layout; the viewport override was reset.
- On 15 October all six model views rendered actual personal usage and the original fictional community preview. Synthetic task enrichment flowed to the experience matrix; a rating changed from 8 to 9 in the dashboard and reopened as 9 on the same task.
- The integrated Task Atlas filters, interaction-label write, value axes, comparisons, companion task links, and community filters were exercised. Actual outcomes remained unknown.
- Integrated narrow layouts had no page-level horizontal overflow in the checked browser width. Original concept source hashes were unchanged.
- The workflow chart connects capture, human task enrichment, and combined model evidence in the demo's green/ivory theme. All four tabs navigate with the expected selected state and source/date context. Targeted HTTP and JavaScript checks cover the added pages and shared navigation.
- The default dashboard and existing `source=demo` URLs now use all six complete original concept renderers. Community Experience again shows its 4×6 rating matrix, bubbles, distribution, context metrics, filters and full feedback flow without captured data. The 23 loader regression checks and five focused HTTP checks pass; browser checks cover every concept and the rating/navigation flow. Saved fictional enrichment is still available explicitly as `source=enriched`.
- The referenced “Identify AI usage quality indicators” chat was read live. Installed CodexBar 0.73.0, the raw cost field inventory, current parser/feedback fields, and all three actual source connections were checked. The plugin page separates capture, enrichment and further work across all six dashboard views. It does not implement the proposed new capture.

- Community Experience now compresses score ranges 1–4 and 9–10 to 10% and 6% of chart width; 4–9 uses 84%. Bubble area is directly proportional to rating count. Each bubble now shows its model ID, reasoning effort, score and count on hover or keyboard focus; Escape dismisses the tooltip. Browser checks confirmed this under time/category filters, with all 24 matrix cells retained.

- Overview cards now use six distinct interface illustrations: task heatmap, event timeline/inspector, value scatterplot, setup comparison, chat/companion panel, and community bubbles/rating grid. These shared vector previews appear in conceptual and saved-data views. All six card destinations and five HTTP tests passed.

- Hosted demo is live at `https://fbn-demo.vercel.app` (production READY; deployed application commit `344700f`) in Vercel project `fbn-demo` (`prj_AnvA2XbvhadizHszsgGjRpN0oLEl`) in the connected team. All four tabs and full concepts remain available; browser-saved fictional enrichment feeds a stateless Python calculation endpoint. Four focused hosted tests passed; the rehearsal saved score 9, preserved it on reload, displayed it in the dashboard, and showed all 25 plugin signals without browser errors. Live personal capture remains local.

## Known limits and choices

- The installed CodexBar JSON exposes aggregate cost, not per-session/task cost. Those fields remain unavailable.
- CodexBar's bucket timezone is not reported; independent snapshots may differ during active work. Direct timestamps use Asia/Macau for the selected date window.
- Task boundaries start provisional; outcomes and correction intent require optional reviewed feedback.
- Automated reviews stay visible in resource totals and are excluded from user-task quality metrics by default.
- Linked tasks keep all captured members/configurations under project filtering.
- Only metadata is collected. Full enabled plugin/skill inventory, nested calls hidden in arguments, human active time, and provider attestation remain unknown.
- Model dashboards refresh on page entry, Apply / refresh, or their own rating/label save. Community-preview ratings remain page-only; personal/demo ratings persist with task enrichment.
- “Cargo” was provisionally interpreted as Kaggriculture/Kaggle; this affected process references only.

## Next action

Invoke the saved skill by its `SKILL.md` path after a task, confirm its range and optionally answer feedback. Use the guide's fictional example for a standalone trial. Preserve the current companion and original gallery; receiving infrastructure, pooled analytics and other harness adapters require separate scope.
