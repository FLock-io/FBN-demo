# FBN working instructions

## Glossary

- FBN: FLock Benchmark Network. Codex: the agent environment supplying local conversation records.
- OpenCode: the agent environment supplying Desktop exports. OpenCode Go: the service running the evaluator for those exports.
- Claude Code: the agent environment supplying JSONL session logs; Claude assesses these sessions itself through the `claude/` skill.
- pi: the agent environment supplying JSONL session files; its FBN command is the extension in `.pi/extensions/`.
- DSH: DeepSeek Harness Desktop, the agent environment supplying session-log ZIP exports and native session snapshots.
- Task: one user objective. Session: one conversation that may contain several tasks. Turn: one cycle of agent work.
- Configuration: the reported model and reasoning setting. Usage: recorded interactions, time and token counts.
- Reviewed feedback: explicit human answers, separate from automatic suggestions or model interpretations.
- Summary library: private saved summaries and their exact versions selected for analytics.
- Source hash: a content fingerprint used to detect changed files and match reviews.
- API: the interface used by browser pages to request local data and actions.
- JSON / JSONL / CSV / SQLite: structured text records / one record per line / a text table / the local database format.
- Skill: reusable agent instructions and helpers. Portable bundle: a generated ZIP archive containing those instructions and executable dependencies.
- Fixture: fictional test data. CodexBar: an optional local usage monitor. Vercel: the fictional demonstration's hosting platform; the separate FBN upload service (fbn-ui) also runs there.
- Upload service: the FBN service storing restricted submissions sent with a personal API key. Upload mode: `ask`, `auto` or `never`. Browser login: connecting a computer to an account by approving it on the service's own page.
- Plugin: this repository as installed by an agent's own plugin manager, from the manifests named under Ownership.

## Scope and source of truth

Maintain one application with a canonical session-analysis workflow and three existing browser views: task summary → task analytics → dashboard. Read `README.md`, `docs/architecture.md` and the relevant usage/development guide. Current source and focused checks establish behaviour; historical plans and checkpoints do not.

The browser retains 00 Overall workflow as shared help, followed by 01 task summary, 02 task analytics and 03 FBN dashboard. Preserve current functionality and local data. Do not restore obsolete wrapper folders, duplicate executable source or superseded concept screens. Earlier versions are available in Git; selected explanations live under `docs/history/`.

## Ownership

- `fbn/session_analysis/`: canonical combined workflow, configuration, restricted submission contract and explicit output policy. `capture/` owns source parsing; `summary/` owns legacy record/checkpoint operations; `analysis/` owns normalisation, contracts, evidence validation and reduction; `transports/` owns model execution. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` own their existing duties and storage paths. `skill/` contains the single canonical skill, launchers, public configuration and references.
- The obsolete `fbn/task_summary/` and `fbn/task_analytics/` forwarding packages have been removed. Import maintained modules directly from `fbn/session_analysis/`; keep the public `python3 -m fbn` maintenance commands routed there. Do not restore forwarding directories, duplicate implementations or a second canonical skill.
- `fbn/dashboard/`: read-only dashboard projection and the separate captured-task input, including its existing database and feedback operations.
- `fbn/app/`: local server and allowlisted browser asset map. `fbn/shared/`: small helpers required by more than one component.
- `web/`: matching task-summary, task-analytics and dashboard folders; `shared/` owns navigation, workflow help, redirects and the fictional hosted adapter.
- `.claude-plugin/`, `.codex-plugin/`, `.agents/plugins/marketplace.json` and `package.json`: plugin manifests for Claude Code, Codex and pi. They point at the maintained skills and extension; never copy executable source for them. They name no version, so each commit on the default branch reaches people who update.
- `tests/`: matching component groups and integration checks. `scripts/`: builds and verification.

Keep parsing and analysis usable without starting the server. The combined workflow captures and validates in memory. Legacy analytics exchanges saved records with the private library. Keep dashboard dependencies out of capture and analysis. Application services coordinate both paths. Avoid general-purpose frameworks or abstractions without a current need.

## Data rules

- Preserve all existing `data/local/` paths, identity/revision fields, review sidecars and processing checkpoints. Do not migrate or delete private data as part of source organisation.
- Read source logs and CodexBar output; never edit their logs, databases, authentication or settings to make an import work.
- Keep configuration separate from usage, human feedback separate from inference, and task-level outcomes separate from whole-session analysis. Completion does not establish acceptance; follow-ups do not automatically mean corrections.
- Preserve unknown versus measured zero/false, partial coverage, stale results and sample sizes. Never silently replace missing personal data with fictional results.
- Keep captured-task database totals separate from summary-derived analytics totals. Aggregate account cost is not an attributable task price.
- For the canonical workflow, detailed content, mappings and source identities stay in memory unless a private archive is explicitly requested. Restricted submission saving defaults on in a dated local folder, with an explicit optout; detailed archive saving remains a separate explicit choice. Legacy private records, feedback and parser offsets remain in their ignored storage paths. Do not add private prompts, credentials, tool arguments, emails or account identifiers to tracked examples, documentation or bundles.
- Render imported strings as text. Do not put private content in browser addresses. Clear transient reader content on reset/navigation.
- Preserve exact source hashes, identities and revisions when selecting inputs or matching reviews. Legacy analytics uses frozen input copies. The canonical workflow freezes inputs in memory; archive reuse includes eligible work, profile, prompts, contracts and implementation. A review edit updates only feedback freshness.
- Serve personal data only on `127.0.0.1`. Tests and previews use temporary workspaces, fictional inputs and disabled real collection.
- Uploading is opt-in and sends only saved restricted submissions that pass validation; never previews, private archives, legacy records or reviews. The service address defaults to `https://benchmark.flock.io`; accept the API key only from browser login (`python3 -m fbn login`, approved by the user on the service's page), from `python3 -m fbn upload setup` in the user's own terminal or from environment variables, and any address override only from the last two; never print a key, and never request, accept or repeat one in chat. Upload settings, key and ledger stay in the user configuration folder (`~/.config/fbn` or `FBN_CONFIG_DIR`), never in the repository, `data/local/` or bundles. Tests isolate that folder, point `FBN_BASE_URL` at a closed loopback port and use a loopback fake service; never let a check reach the real service. The hosted build and the web reviewer never upload.

## Checks and builds

Run focused checks while editing; run `python3 scripts/check.py` after shared-path changes and before handoff. It covers Python and browser-code tests, syntax, a temporary portable build and maintained-source privacy checks. Local server tests require temporary loopback ports. Add regression checks for actual persistence, counting or boundary bugs.

`scripts/build_skill.py` assembles a portable archive directly from maintained source into ignored `output/build/`. Never commit generated executable copies or archives. Verify an extracted bundle independently of the checkout when changing packaging.

The hosted build uses `scripts/build_hosted.py`, `web/shared/hosted.js` and `api/demo.py`. It serves fictional data only and must never invoke live collection or analytics. Keep deployment exclusions for local data, environment files, user documents, skill instructions and output. A commit or successful build does not confirm deployment.

## Work and documentation

Inspect repository status before editing and preserve unrelated changes. Work within the user's authorised scope through verification. Commit, push, deployment and external sharing need existing user authorisation; this restructure does not grant it.

Use completion notifications or blocking waits for long work. Keep progress updates useful. Do not introduce mandatory review agents or repeated approval stages. Delegate independent work with disjoint ownership and preserve other work.

README is the system introduction; `docs/usage.md` owns operations, `docs/architecture.md` owns boundaries, and `docs/development.md` owns builds/checks/releases. Archive dated evidence rather than appending progress logs to active guides. Every created or materially edited behaviour-guiding file needs a near-top `## Glossary`.

Report working behaviour, how to run it, checks performed and material limits. Describe the plugins as what they are: a way to install this prototype's skill or extension. Do not describe the prototype as a community benchmark or proof of the actual served model.

## Canonical session workflow

Run `python3 -m fbn session-analysis`; restricted submission saving defaults on and detailed archive saving defaults off. The default destination is `data/local/task-summary-YYYY-MM-DD/<session-label>-<random-id>.json`, using the Asia/Shanghai date. A copy installed by a plugin manager saves under `reports/` in the user configuration folder, because an update replaces that copy. `--no-save-submission` opts out. Use `--session-name` to label a file; otherwise the source filename is used. DSH uses a generic default label because native archive names embed source identities. Use the resolved source-specific profile for both model stages. Codex uses `gpt-6-luna` with medium reasoning. OpenCode and DSH sessions use OpenCode Go with `deepseek-v4.1-flash` and high reasoning. pi session files and saved Claude Code logs use the Codex profile. In a live Claude Code session, Claude assesses the work itself through the `claude/` skill, and the helper reads only the log of the session it runs in. The format of that log can change in any release: a field that can't be read is unknown, never guessed. Require the resolved evaluator and stop if it is unavailable. Apply no-save rules to application-managed content: keep requests, responses and detailed working records in memory and do not write raw diagnostics. Launch Codex without an added operating-system write-denial wrapper, retaining ephemeral sessions and disabled history. This rule does not guarantee the absence of Codex-managed runtime files. Do not claim live model support from configuration or mocked checks.

Default previews, browser results and downloads use the validated restricted submission. Never emit narratives, quotes, source identities, exact timestamps or raw diagnostics into these surfaces. In-session invocation freezes an explicit cutoff and asks the three review questions together once; an unanswered prompt stays pending. Batch mode never prompts. After a saved run, the upload mode decides whether to ask once, send or do nothing; an unset mode is asked first in session. Batch mode uploads only with `--upload`, and no-save means no upload. Upload failures never change the saved submission. Detailed archives require their own explicit option and owner-only atomic publication. Legacy commands retain their documented private persistence behaviour.
