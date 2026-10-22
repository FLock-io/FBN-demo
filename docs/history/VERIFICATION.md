# Local demonstration verification

Archived evidence: paths and version claims describe the earlier layout. See the [current README](../../README.md) and [architecture](../architecture.md).

## Glossary

- Vercel: the hosting platform for the fictional production demo.
- Hosted demo: the deployed interface using fictional sessions and browser-saved visitor edits.

- Conceptual preview: the full intended interface and interactions, demonstrated with illustrative data even when capture is unavailable.

- FBN: FLock Benchmark Network.
- CodexBar: the installed usage monitor used for account and resource capture.
- Native request record: a Codex usage record with a request identity and recorded token counts.
- JSON: structured text data returned by the local server.
- Loopback: a network address that stays on this computer.
- Synthetic: fictional examples, separate from captured personal usage.
- Smoke flow: a short exercise of the main user journey.
- Observatory: the model dashboard incorporating the six original FBN concepts.
- Product mode: usage tracking and enrichment, or model dashboard; source selection is separate.
- Product tab: one section in the shared navigation numbered 00 through 03.
- Experience score: optional task feedback from 1 to 10, separate from outcome and reuse.
- Capability map: an inventory separating implemented capture, reviewed feedback and proposed integrations.

Checked on 14 October 2026, Asia/Macau. This covers the local proof of concept, not native plugin installation or a public benchmark.

## Real-data evidence

The documented absolute `run.py` command was started from `/private/tmp` and served the dashboard at `http://127.0.0.1:8775`. Actual recent sessions, reported model/effort, token categories, system state, source status, and CodexBar's aggregate estimated cost were inspected in the browser.

Two completed sessions were independently reread and deduplicated by native request identity. Their bounded source totals matched the dashboard exactly. The independent local aggregate also matched CodexBar at the checked snapshot. Personal counts and opaque identifiers are saved only in ignored `output/local/token-verification.json`. Active work can move the two snapshots apart between captures.

## Focused automated checks

`python3 -m unittest discover -s tests -v` checks:

- native/cumulative counter overlap and unchanged reimports;
- duplicate and conflicting request records;
- appended complete records, trailing partial lines, counter resets, and file rewrites;
- feedback and reviewed interaction labels after engine restart;
- splitting, linking, unlinking, and linked configurations under project filtering;
- source failure, stale cached data, and independent healthy session capture;
- omission of conversation text, arguments, identities, and paths from export;
- separation of actual and synthetic data;
- date/project filtering and automated-review exclusion from user-task metrics;
- browser-facing JSON reads, feedback writes, export, rejected cross-origin writes, and unavailable private file routes.

`node --check app/app.js` checks JavaScript syntax.

## Browser smoke flow

The Codex in-app browser exercised:

1. Actual personal usage, a project filter, and the Task Atlas with unknown outcomes retained.
2. Rapid actual/synthetic switching; a stale-response race was found and fixed.
3. Synthetic optional feedback saved, reloaded, and recovered after stopping and restarting the process. This verified persistence without inventing outcomes for real tasks.
4. Task splitting, linking across two sessions, and shared feedback.
5. Follow-up filtering and a reviewed correction label, recovered after restart.
6. Category/difficulty filtering and a low-repair threshold changing the confirmed numerator.
7. A temporary second local server with an intentionally unavailable helper and a private database snapshot. Actual sessions refreshed while CodexBar's saved cost/quota cards visibly became stale. That server was stopped afterward.
8. Narrow viewport checks for Companion, Atlas, and Lens. A select-control overflow was found and fixed; no page-level horizontal overflow remained in the checked narrow layout. Temporary viewport settings were reset afterward.

Current limitations are explicit in the interface: individual session/task cost is unavailable; outcome/correction intent requires feedback; full enabled plugin/skill inventory, human active time, and provider attestation are unknown. Text and arguments are intentionally absent from normalized state.

## Two-mode integration checked on 15 October 2026

The working usage/enrichment interface and copied Observatory are served from one repository and local server. Shared top navigation switches modes; tracking source and dates carry into the model dashboard, and task links select the correct saved segment.

The focused suite now has 22 passing tests. Added checks cover all seven Observatory routes and shared assets, persisted experience scores, tracking feedback read by `/api/observatory`, dashboard writes read back by tracking, optional whole-number rating validation, mixed tasks counted once, excluded tasks omitted, separate actual/synthetic datasets, and allowlisted projection without private source content.

The browser exercised all six model views with actual personal usage and the original fictional community preview. Actual outcomes remained unknown. A synthetic task received category/difficulty/outcome/correction/reuse feedback and an experience score of 8 in tracking. The dashboard displayed 8; saving 9 in its experience form updated the same task, and its enrichment form reopened with 9 after reload. Follow-up classification saved through the shared interaction-label route. Task/category filters, low-repair threshold, resource axes, comparison controls, task links, and original community time/category filters were checked.

The cost axis displayed unavailable rather than plotting invented task prices. Completed elapsed and token axes displayed recorded values. Actual personal ratings did not inherit fictional community values. Switching between source datasets stayed explicitly labelled.

Narrow checks measured a 506 CSS-pixel viewport in this browser environment. The original and personal experience matrices, personal comparisons, and tracking mode had no page-level horizontal overflow. Matrices retain internal horizontal scrolling. The temporary viewport override was reset.

Source hashes confirm the original `../conceptual-design/` HTML and shared assets were unchanged. The integrated copies are under `app/observatory/`. Personal previews and verification output remain in ignored `output/local/`.

## Workflow and tab update, 15 October 2026

The shared navigation reads left to right: 00 - Overall workflow, 01 - FBN - plugin component, 02 Usage enrichment, 03 FBN dashboard. The workflow page connects plugin capture → task enrichment → combined model evidence, using the existing green and ivory palette. The plugin page was initially empty; the subsequent capability-page work below fills it.

All four tabs were exercised in the browser, including selected states, retained personal source/date context, and a community-preview round trip through the workflow page. The chart stacks vertically at the checked 506 CSS-pixel narrow viewport with no page-level horizontal overflow; the viewport override was reset. The five focused HTTP tests passed with the new pages and stylesheet included, and changed JavaScript files passed syntax checks.

## Plugin capability page, 15 October 2026

The live referenced chat “Identify AI usage quality indicators” was read before using its outcome-centered proposals. Installed CodexBar 0.73.0 and a fresh raw cost-field probe confirmed provider/daily/model/project aggregates, without individual session-row arrays. The current collector's source/feedback fields and live local API were checked. Key-only probe evidence remains in ignored `output/local/codexbar-capability-keys.json`.

Tab 01 now contains 25 expandable signal entries across current capture, user enrichment and further work. All six dashboard selectors plus All signals were exercised; each displayed its corresponding inputs, present capabilities, gaps, definitions and dashboard link. Planned enrichment fields remained labelled as unimplemented. A Value Frontier link opened the matching personal view, and the top navigation returned to the plugin page with source/date context preserved.

The page read all three actual source-health states and capture times successfully. No personal usage values or feedback were written. The five focused HTTP tests passed with plugin assets included, and `node --check app/plugin.js` passed. The capability map and expanded indicator table had no page-level horizontal overflow at a measured 354 CSS-pixel narrow viewport; the table scroll stayed inside its wrapper. The temporary viewport override was reset.

This is a capability visualization and read-only health display. It does not enable acceptance-time capture, repair/active-time tracking, host artifact events, task pricing, local classification or multi-user collection.

## Complete conceptual preview restored, 15 October 2026

The earlier integration routed `source=demo` into a reduced saved-data renderer. The demo now defaults to the original complete concept renderers for the overview and all six dashboard pages. `source=community` remains a compatible alias. The explicit personal and persistent fictional saved-data views remain available at `source=personal` and `source=enriched`. The original gallery files were not edited; the incorporated Community Experience renderer is byte-identical to its original, and the shared concept renderer differs only in navigation labels and selector.

Browser checks confirmed 24 matrix cells, 22 populated score bubbles, all ten distribution buckets, the context sidebar, reported-done/corrections/reuse metrics, and the original 477 illustrative ratings. Seven-day/24-hour and category filters changed the displayed cohort. Selecting a different cell opened its matching form; a score with outcome, corrections and reuse feedback appeared in the matrix/details, and Clear restored sample-only feedback. Every dashboard concept rendered with its original controls. Navigation through tabs 00, 02 and 03 retained the full-preview selection. The saved fictional enrichment view also remained accessible. No persistent feedback or actual usage was changed.

`node --test tests/dashboard_preview.test.cjs` passed 23 checks: every concept route loads the full preview without a working data API, default/legacy URLs preserve it, stale source storage cannot override it, and explicit saved-data sources select the correct pipeline. The five HTTP tests passed, including both original concept scripts. Changed JavaScript passed syntax checks. Loopback HTTP tests required execution outside the filesystem sandbox so temporary local ports could bind. Screenshot: ignored `output/local/community-preview-restored.png`.

## Community chart spacing and bubble size, 15 October 2026

The integrated chart now uses a continuous compressed score scale: 1–4 occupies 10% of its width, 4–9 occupies 84%, and 9–10 occupies 6%. The background bands, tick labels, and bubble positions share that mapping; visible text and boundary guides identify the compressed ranges. Bubble radius is three times the square root of rating count, so area is directly proportional to count. The additive radius offset was removed, making differences in rating volume more visible.

Browser checks compared circle geometry with the displayed counts: the default smallest/largest groups had 9 and 37 ratings, with radii 9 and 18.248. The area-to-count ratio remained constant under the 24-hour/research filter (15 bubbles). All 24 matrix cells and existing controls remained available. JavaScript syntax and whitespace checks passed. The original concept gallery is unchanged; the refinement lives in the integrated renderer. Screenshot: ignored `output/local/community-bubble-scaling.png`.

## Quality bubble hover details, 15 October 2026

Every populated quality bubble now has a visible pointer-hover/keyboard-focus tooltip with model ID, reasoning effort, mean score and rating count. Native title text and accessible names carry the same information. Smaller circles render above larger circles so overlapping points remain available to inspect. Tooltips stay inside the viewport, follow their point on scroll/resize, reset on filtering, and dismiss with Escape.

Browser checks confirmed all 22 bubbles have identity labels, inspected Astra/ultra and Sol/medium, exercised keyboard focus and Escape, and confirmed the 24-hour filter updates the Astra tooltip to 7.5/10 with 2 ratings before returning to 7.8/10 with 9 ratings for the seven-day view. JavaScript syntax and whitespace checks passed. Screenshot: ignored `output/local/community-bubble-tooltip.png`.

## Representative overview artwork, 15 October 2026

Replaced the repeated bar decorations with six distinct vector illustrations of each destination: Task Atlas heatmap, Interaction Lens timeline/classification inspector, Value Frontier scatterplot/budget line, Comparison Lab configuration panels, Plugin Companion workspace/feedback panel, and Community Experience bubbles/rating matrix. `assets/previews.js` supplies shared decorative artwork to both overview renderers and loads on the overview document. Artwork values are illustrative thumbnails, not live dashboard measurements.

Browser checks verified all six card links opened their matching pages, six illustrations rendered in the saved fictional enrichment view, and no page-level overflow or browser errors occurred in the desktop preview. The five focused HTTP checks passed with the new asset included; all changed JavaScript passed syntax checks. Original concept gallery files and all subpage features remain intact. Screenshot: ignored `output/local/overview-page-previews.png`.

## Permanent Vercel production deployment

The connected Vercel team created project `fbn-demo`. The production deployment was verified READY, with application commit `344700fbbcd0478d8779fa609cde94e4e03ec020` and stable alias `https://fbn-demo.vercel.app`. The native Vercel connector confirmed the project, commit, production target, ready state and alias. CLI upload was 271.8 KB across 44 files; its build generated 24 browser assets and packaged a Python 3.12 function. Local data, environment files, credentials and user documents were excluded explicitly.

Four hosted-adapter tests passed: feedback persists through independent requests, visitor state is isolated, split/link/interaction labels survive reconstruction, personal-source requests are rejected, and the static build contains browser assets only. The local hosted rehearsal exercised all four tabs, saved score 9, reloaded it, and showed it in the saved-enrichment dashboard.

At the production URL, browser checks loaded the fictional sessions, saved/reloaded accepted feedback with score 9, and downloaded a valid synthetic `fbn-summary-1` export. The dashboard showed all six representative overview visuals; Community Experience showed 22 labelled quality bubbles and the model/effort tooltip; the plugin page showed all 25 signal entries; workflow navigation returned to tab 00. No browser errors were reported in the final live check. Screenshot: ignored `output/local/hosted-production.png`.

Personal collection remains on the local loopback application. The hosted API does not import local source records, share a persistent database, or receive CodexBar account credentials. Fictional edits persist in the visitor's browser and are sent to the calculation function only to reconstruct that visitor's demo. The original local HTML does not load the hosted adapter. Git auto-deploy was not configured; future releases use the linked production deploy command in README.
