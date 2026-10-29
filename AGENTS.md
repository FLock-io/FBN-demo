# FBN working instructions

## Glossary

- FBN: FLock Benchmark Network. Codex: the agent environment supplying local conversation records.
- Task: one user objective. Session: one conversation that may contain several tasks. Turn: one cycle of agent work.
- Configuration: the reported model and reasoning setting. Usage: recorded interactions, time and token counts.
- Reviewed feedback: explicit human answers, separate from automatic suggestions or model interpretations.
- Summary library: private saved summaries and their exact versions selected for analytics.
- Source hash: a content fingerprint used to detect changed files and match reviews.
- API: the interface used by browser pages to request local data and actions.
- JSON / JSONL / CSV / SQLite: structured text records / one record per line / a text table / the local database format.
- Skill: reusable agent instructions and helpers. Portable bundle: a generated ZIP archive containing those instructions and executable dependencies.
- Fixture: fictional test data. CodexBar: an optional local usage monitor. Vercel: the fictional demonstration's hosting platform.

## Scope and source of truth

Maintain one application with three components: task summary → task analytics → dashboard. Read `README.md`, `docs/architecture.md` and the relevant usage/development guide. Current source and focused checks establish behaviour; historical plans and checkpoints do not.

The browser retains 00 Overall workflow as shared help, followed by 01 task summary, 02 task analytics and 03 FBN dashboard. Preserve current functionality and local data. Do not restore obsolete wrapper folders, duplicate executable source or superseded concept screens. Earlier versions are available in Git; selected explanations live under `docs/history/`.

## Ownership

- `fbn/task_summary/`: source parsing, task/session records, recovery, review, library and analytics input selection. `skill/` contains maintained instructions, examples and launchers, without copied executable modules.
- `fbn/task_analytics/`: evidence pipeline, model execution, run freshness state and saved-result loading. `service.py` owns jobs; `state.py` owns run metadata; `results.py` owns validated browser projections and their cache.
- `fbn/dashboard/`: read-only dashboard projection and the separate captured-task input, including its existing database and feedback operations.
- `fbn/app/`: local server and allowlisted browser asset map. `fbn/shared/`: small helpers required by more than one component.
- `web/`: matching task-summary, task-analytics and dashboard folders; `shared/` owns navigation, workflow help, redirects and the fictional hosted adapter.
- `tests/`: matching component groups and integration checks. `scripts/`: builds and verification.

Keep parsing and analysis usable without starting the server. The analytics pipeline exchanges saved records with summary generation; it must not depend on summary-generation or dashboard internals. Application services may coordinate the components. Avoid general-purpose frameworks or abstractions without a current need.

## Data rules

- Preserve all existing `data/local/` paths, identity/revision fields, review sidecars and processing checkpoints. Do not migrate or delete private data as part of source organisation.
- Read source logs and CodexBar output; never edit their logs, databases, authentication or settings to make an import work.
- Keep configuration separate from usage, human feedback separate from inference, and task-level outcomes separate from whole-session analysis. Completion does not establish acceptance; follow-ups do not automatically mean corrections.
- Preserve unknown versus measured zero/false, partial coverage, stale results and sample sizes. Never silently replace missing personal data with fictional results.
- Keep captured-task database totals separate from summary-derived analytics totals. Aggregate account cost is not an attributable task price.
- Personal records, mappings, feedback and parser offsets belong in ignored private storage. Do not add private prompts, credentials, tool arguments, emails or account identifiers to tracked examples, documentation or bundles.
- Render imported strings as text. Do not put private content in browser addresses. Clear transient reader content on reset/navigation.
- Preserve exact source hashes, identities and revisions when selecting inputs or matching reviews. Analytics uses frozen input copies; a changed selection or review must invalidate freshness.
- Serve personal data only on `127.0.0.1`. Tests and previews use temporary workspaces, fictional inputs and disabled real collection.

## Checks and builds

Run focused checks while editing; run `python3 scripts/check.py` after shared-path changes and before handoff. It covers Python and browser-code tests, syntax, a temporary portable build and maintained-source privacy checks. Local server tests require temporary loopback ports. Add regression checks for actual persistence, counting or boundary bugs.

`scripts/build_skill.py` assembles a portable archive directly from maintained source into ignored `output/build/`. Never commit generated executable copies or archives. Verify an extracted bundle independently of the checkout when changing packaging.

The hosted build uses `scripts/build_hosted.py`, `web/shared/hosted.js` and `api/demo.py`. It serves fictional data only and must never invoke live collection or analytics. Keep deployment exclusions for local data, environment files, user documents, skill instructions and output. A commit or successful build does not confirm deployment.

## Work and documentation

Inspect repository status before editing and preserve unrelated changes. Work within the user's authorised scope through verification. Commit, push, deployment and external sharing need existing user authorisation; this restructure does not grant it.

Use completion notifications or blocking waits for long work. Keep progress updates useful. Do not introduce mandatory review agents or repeated approval stages. Delegate only when the user or applicable instructions authorise it; assign disjoint ownership and preserve other work.

README is the system introduction; `docs/usage.md` owns operations, `docs/architecture.md` owns boundaries, and `docs/development.md` owns builds/checks/releases. Archive dated evidence rather than appending progress logs to active guides. Every created or materially edited behaviour-guiding file needs a near-top `## Glossary`.

Report working behaviour, how to run it, checks performed and material limits. Do not describe the prototype as an installed native plugin, a community benchmark or proof of the actual served model.
