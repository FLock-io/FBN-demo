# Development, builds and verification

## Glossary

- FBN: FLock Benchmark Network. Fixture: fictional input used for examples and tests.
- OpenCode Desktop: an agent app that exports sessions. OpenCode Go: the service that runs FBN’s evaluator for those exports.
- DSH: DeepSeek Harness Desktop, the application providing native session commands and observations.
- HTTP: Hypertext Transfer Protocol, used by the local service interfaces exercised in tests.
- pi: a coding-agent harness whose saved session files FBN can read; its FBN command is a pi extension.
- Integration check: a check spanning component boundaries. Loopback: the local-only network address `127.0.0.1`.
- API: the interface used by browser pages to request data and actions. ZIP: the portable archive format.
- Snapshot: a fixed copy of selected data. Manifest: its inventory, source identities and content hashes.
- Vercel: the hosting platform. Static build: files served without application server functions.
- Portable bundle: generated instructions and executable dependencies that run outside this checkout.
- Claude chat skill: the `claude/` skill in which Claude assesses its own visible conversation in Claude chat, Cowork or Claude Code, and a helper validates and saves the restricted record.
- Plugin: this repository as installed by an agent's own plugin manager. Marketplace: the list of plugins such a manager reads. PKCE: proof that the program that finishes a login is the one that started it.
- CI: continuous integration, automated repository checks. Vercel: the fictional demonstration's hosting platform.
- Host adapter: executable integration with a conversation's application. Runtime binding: host-provided session and invocation identity. Controller: the in-memory owner of that run and its feedback/publication lifecycle.
- MCP: Model Context Protocol, used by local tools and structured feedback requests. Smoke test: a small controlled end-to-end check. Controlled answers are declared fictional test data, never ratings of real user work.
- SDK: software development kit, providing programmatic host interfaces. App-server: the Codex interface used by its clients.
- TypeScript: typed JavaScript used for `.ts` host entry points. Type stripping: Node.js removes type annotations to execute those files; it does not type-check them. Compiler: a separate tool checking TypeScript types.
- Upload service: the FBN service storing restricted submissions sent with a personal API key. Fake service: a loopback test server that scripts that service's answers. Upload settings: mode, service address, key and ledger in the user configuration folder.
- Antigravity CLI is Google’s command-line client, named `agy`. It runs independent evaluations through the signed-in Google AI plan and pins `gemini-4-hydrogen-medium`.
- Antigravity App is Google's desktop agent application. Its checkpoint is an opaque reference binding inspected work, its invocation and the requested destination.


## Unified session analysis

`fbn/session_analysis/` owns the canonical workflow. `capture/` reads source records; `summary/` preserves legacy capture/checkpoint behaviour; `analysis/` validates evidence and reduces outcomes; `transports/` executes model stages. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` retain existing private storage responsibilities. The old forwarding packages have been removed; all callers import these maintained modules directly. The detailed legacy workflow below remains available for maintenance.

The canonical path holds detailed inputs, narrative, evidence and assessment in memory. It resolves `skill/models.json` once and uses the same pinned evaluator for both requests. Codex uses `gpt-6-luna` with medium reasoning. OpenCode Desktop exports use OpenCode Go with `deepseek-v4.1-flash` and high reasoning. Antigravity pins `--model gemini-4-hydrogen-medium` for both stages through the signed-in Antigravity CLI. pi session files use the Codex evaluator. Unsupported profiles, identity mismatches and unavailable runtimes fail without fallback. Work-model usage and evaluator usage remain separate. The local API at `/api/session-analysis/` invokes the same workflow; job state and detailed working data remain in memory; validated restricted results save to the chosen local folder.

A restricted `fbn-session-submission-1` record contains only allowlisted labels, numbers, Shanghai calendar dates for the observed work interval, and optional structured feedback. It excludes conversation, free-text narrative, quotes, source identities, paths, hashes and exact timestamps. It is also the only record the optional upload client sends; checks exercise that client against a loopback fake service only. Restricted submissions save by default under `data/local/task-summary-YYYY-MM-DD/` with a sanitized session label and random suffix. The date uses Asia/Shanghai; `--session-name` overrides the source-filename label and `--no-save-submission` disables saving. Detailed content requires an independently requested owner-only `fbn-private-session-archive-1` archive. Existing source files, reviews and databases are never migrated.

Build with `python3 scripts/build_skill.py`; verify the extracted `fbn-session-analysis/` bundle independently of the checkout. The generated archive includes canonical runtime modules, prompts, public configuration and maintained capture launchers. Never commit generated executable copies. Run `python3 scripts/check.py` for the complete repository gate. Tests use fictional input and controlled workspaces; human prompts use test doubles.

Codex's default local skill uses `codex_context.py` and `codex_skill.py` through `skill/scripts/fbn_codex_session.py`. Its context tests cover exact runtime identity, invocation exclusion and unchanged frozen prefixes; launcher tests cover feedback, cancellation and publication through the common controller. Verify its extracted-bundle entry from outside the checkout. `--inspect` is a context-only runtime probe, with no evaluator request or report save. Passing it establishes shell-context discovery, not a full live evaluator run or the optional MCP adapter's independent tool-call binding.

The Codex adapter enforces application-level no-save: payloads use process pipes, temporary files contain only public contracts/instructions, and raw subprocess diagnostics never enter saved output. It launches Codex directly with ephemeral sessions, history disabled and tool execution disabled; no added operating-system write block is required. Codex-managed startup/cache files and provider retention are outside this application rule. Verify application persistence with fictional private markers; distinguish mocked checks from live model access. Use the normal approval mechanism if the surrounding execution sandbox prevents an authorized smoke test. A configured name does not independently verify a provider-served model identity.


## Maintain source once

Edit the three components under `fbn/` and their matching folders under `web/`. `fbn/app/assets.py` owns public asset routes for both local and hosted serving. Tests follow the same ownership under `tests/`; shared server/hosting/privacy checks live in `tests/integration/`.

The root README explains the system. `usage.md` owns operations and `architecture.md` owns dependencies and data boundaries. Dated observations belong in `history/`; avoid duplicating current instructions across multiple checkpoints. Behaviour-guiding documents require a near-top glossary.

## Checks

Python 3.9+ runs the application and tests; Node.js 22.23+ runs browser-code, TypeScript entry points and syntax checks. The complete command is:

```bash
python3 scripts/check.py
```

It runs all Python tests recursively, all browser-code tests, temporary portable and Claude chat skill builds, maintained-source privacy checks and JavaScript syntax checks. Local HTTP tests need permission to bind temporary loopback ports. They use temporary data directories and fictional sources. No model execution, real upload or deployment is part of this command.

Upload checks never read personal upload settings. `tests/__init__.py` and `scripts/check.py` point `FBN_CONFIG_DIR` at a temporary folder with mode `never`, remove `FBN_API_KEY` and set `FBN_BASE_URL` to the closed loopback port `http://127.0.0.1:9`, so no check can reach the built-in production address; `RepositoryDefaultsTests` fails if that isolation is missing. Upload unit tests use the same closed port until they start their fake service. `tests/session_analysis/test_upload.py` runs the client, settings, ledger, decision state machine and command against a loopback fake service, including retries, redirects, rejected keys and service rejections. `test_login.py` runs browser login against the same kind of fake service with a fictional browser: PKCE, answers that belong to another login, declining, timeouts, failures and keeping the key out of the output. `test_upload_integration.py` covers the controller hook, the batch `--upload` flag, the Codex MCP elicitation, the OpenCode form and the Claude helper. `pi_extension_upload.test.cjs` and the DSH native adapter tests cover the TypeScript question loops with a stubbed `decide` command. Test API keys are built at runtime (`"flk_" + "a" * 43`) because the privacy scan rejects key-shaped strings in tracked files. These checks establish the client contract as documented by fbn-ui. A manual check on 2026-12-08 confirmed that the deployed service rejects missing and made-up keys with `401`, so the address, HTTPS and status mapping work; the success path needs a real key and was not part of it.

The check also parses maintained TypeScript resources under `.codex/extensions`, `.dsh/extensions` and `scripts/harness`. Pi-specific implementation and tests remain unchanged. Common contract tests cover private input/verification roundtrips over actual child pipes, controller cancellation/publication, source freshness, duplicate/stale feedback and controlled evaluator process-group cleanup. Launcher regressions verify exact protocol bytes, exit-code propagation, cooperative shutdown and a backend ignoring shutdown while an evaluator has its own process group. The forced-cleanup regression requires process-inspection access; use the normal test approval mechanism if the sandbox denies it. An extracted native bridge test runs both semantic stages with a declared fake evaluator outside the checkout. Those checks establish executable integration and packaging, not access to a real model.

Focused commands:

```bash
python3 -m unittest discover -s tests -v
node --test tests/task_summary/*.test.cjs tests/task_analytics/*.test.cjs tests/dashboard/*.test.cjs tests/integration/*.test.cjs
python3 scripts/build_skill.py --check
python3 claude/build_skill.py --check
python3 scripts/check_repository_privacy.py
git diff --check
```

The privacy scanner reads tracked files plus new maintained files under the known source, test and documentation paths. It also inspects a generated portable archive when present. Unrelated untracked research files are outside that source allowlist; a clean scan is not evidence that arbitrary private files are publishable. Inspect any additional publication files explicitly. Historical commits are outside the scan.

## Portable session-analysis build

```bash
python3 scripts/build_skill.py
```

Output: ignored `output/build/fbn-session-analysis.zip`. Use `--zip PATH` for another destination. The builder reads maintained instructions/examples from `fbn/session_analysis/skill/` and selected Python modules from `fbn/`, assembling their executable copies and checksum manifest inside the archive. It never synchronises a second tracked source tree.

The explicit native resource inventory preserves `.codex/extensions/fbn-session-analysis.ts`, `.dsh/extensions/fbn-session-analysis.ts`, the shared TypeScript launcher, `.codex/hooks.json`, `.codex/README.md` and controlled Codex helpers in the archive, while `scripts/fbn_codex_session.py`, `scripts/fbn_opencode_session.py` and `scripts/fbn_upload.py` are packaged from `fbn/session_analysis/skill/scripts/`. The upload modules travel with the other `fbn/session_analysis/` modules; the archive never contains upload settings, keys or the ledger. The bundle retains one canonical `SKILL.md`; host-specific skill aliases remain in the checkout. The entries discover the Python runtime under the extracted bundle's `scripts/` directory. This does not register plugins into a user's applications. The privacy check permits only the three named public `.codex/` resources and continues rejecting personal configuration/authentication files. Keep installed configuration and credentials outside archives.

## Controlled native checks

Use disposable fictional sessions and dedicated test profiles. Existing authenticated evaluator integrations may be used for explicitly requested live verification; do not copy secrets into profiles or report raw model output. Run native-interface fixtures first, then real evaluator checks after maintained source is stable, because implementation changes during evaluation correctly invalidate publication.

`python3 -B -m tests.session_analysis.dsh_runtime_smoke` exercises the installed DSH command, session and question services with a declared fake evaluator; `--live-evaluator --timeout 600` selects the configured real evaluator. It uses a temporary DSH home/profile and does not open or restart Electron. Runtime-native evidence is distinct from a rendered Desktop interaction. The native plugin subprocess uses the host process's operating-system access; the read-only-directory case verifies operating-system denial, not DSH per-session file-policy enforcement. The compatibility skill uses DSH's confined shell for that policy.

`python3 -B scripts/smoke_opencode.py --fixture-evaluator` exercises the actual installed OpenCode service with a symlinked `fbn-session-analysis-opencode` skill (no MCP server), a declared fictional work-model endpoint, host-injected `OPENCODE_SESSION_ID` shell binding and session-owned native forms. `--live-evaluator` retains the fictional work but selects the unchanged authenticated FBN evaluator. Its disposable service/profile uses the active service API for capture; a nested exporter must not recover and abort the active run.

`python3 -B integrations/codex/smoke.py` starts a dedicated Codex app-server client with process-local FBN registration and fictional conversations. It honours normal hook trust. The exact new hook must be reviewed through the host's supported interface; an untrusted hook is an unmet prerequisite, not a reason to use a trust-bypass flag. Runtime metadata and native-form probes are separate from a successful source-bound FBN run.

From the source checkout, add `--fixture-evaluator` to run the actual-host skip/dismiss/cancel/permission/shutdown matrix without real FBN evaluator requests. It retains production runtime binding and native forms; the test-only evaluator/server resources are excluded from portable bundles. Outer Codex work/tool turns still use existing authentication. These fixture cases establish lifecycle behaviour separately from the full real-evaluator smoke.

Cancellation closes an active OpenCode Go response when available and prevents subsequent stages/publication. If cancellation arrives while the HTTP connection is opening, completion of that request remains bounded by its configured timeout; it is not a guarantee that the provider stops processing an already submitted request. Codex evaluator subprocesses opt into owned process-group cancellation through the new controller; legacy callers retain their existing execution path.

`--check` builds and verifies a temporary archive without requiring a committed or pre-existing bundle. Distribution tests also extract a real generated archive, run task and batch flows outside the repository, simulate unavailable Unix file locking, reject changed/extra/duplicate archive members, and check reproducible bytes.

Older Python import/command aliases have been removed. Current commands are `python3 -m fbn session-analysis`, `task-summary`, `batch-summary` and `analytics`, all routed directly to maintained modules. Earlier browser addresses remain centrally mapped or redirected with their query context preserved.

## Antigravity verification

The [acceptance suite](../tests/antigravity_acceptance/README.md) installs the workspace skill and runs its published commands against a fictional chat, a scripted evaluator and a local upload service. It includes the component checks and browser reviewer tests. Run from the checkout under test.

The App adapter targets the observed 2.39.0 parent shell metadata, step boundaries and native questionnaire result format. Keep parser fixtures fictional. Unit tests establish capture, context, feedback and publication rules, while actual App runs establish skill discovery, current conversation identity and rendered form behavior. Record those categories separately from tests using the real evaluator in [the dated verification report](history/2026-12-12-antigravity-verification.md). Successful fixture or bundle tests alone do not establish current-chat parity.

```bash
python3 -m tests.antigravity_acceptance -v
python3 scripts/build_skill.py --check
python3 scripts/check_repository_privacy.py
python3 scripts/check.py
git diff --check
```

Repository tests isolate upload settings through `tests/__init__.py`. Preserve that isolation for focused tests and use a loopback fake service for upload checks. Use fictional content for any authorized real evaluation and exercise both semantic stages. Antigravity uses the signed-in Google AI plan through the official `agy` client. Both stages pin `--model gemini-4-hydrogen-medium`. Configuration and simulated tests alone do not establish live Gemini access. The CLI can create its own history even for previews. FBN attempts to clean up only its newly created evaluator sessions through `agy conversations clean`. In testing, the CLI retained local transcripts after cleanup. Never send test reports to the production upload service.

Verify installation from a temporary extracted archive outside the checkout, including paths with spaces and apostrophes. The archive retains one canonical `SKILL.md` and ships the Antigravity alias as `references/antigravity.md`. Its installer creates an alias with absolute sibling launcher paths. Tests must cover existing directories and symlinks without overwriting them. `integrations/antigravity/` is excluded from deployment. No generated executable copies or personal installation settings belong in tracked source.

For actual host checks, use isolated fictional chats and a temporary workspace skill installation. Verify two open conversations, parent and auxiliary context, repeated invocation, appends outside the frozen prefix, changed earlier work, exact submitted choices, partial and complete Skip, dismissal, cancellation, denied output, preview, save and replay. The host presents the three questions as pages in one questionnaire. Verify every option, including all six choices on the last page, and distinguish its Skip radio option from the navigation Skip action. Load generated restricted reports in all three browser views through an isolated local server.

Electron's `--user-data-dir` alone isolates UI storage but does not isolate App transcripts or shared settings. Installed 2.39.0 application code resolves those separately beneath the operating-system home directory. Inspect any supported isolation mechanism before launching a separate profile, and preserve the person's existing configuration. Missing host contracts must defer evaluation or publication rather than cause transcript discovery by modification time. Troubleshooting and removal instructions are in [usage](usage.md#antigravity-app).

## Plugins

The manifests are `.claude-plugin/plugin.json` and `marketplace.json` for Claude Code, `.codex-plugin/plugin.json` and `.agents/plugins/marketplace.json` for Codex, and `package.json` for pi. They name no version: installed copies follow the default branch, so merge only what is ready to use. `tests/integration/test_plugins.py` checks that they agree and point at maintained files. To try them, serve a copy of the repository from a local git server, or use its path, with separate settings folders so that your own agents are untouched:

```bash
claude plugin validate .
CLAUDE_CONFIG_DIR=/tmp/fbn-claude claude plugin install fbn --marketplace /path/to/copy
CODEX_HOME=/tmp/fbn-codex codex plugin marketplace add /path/to/copy
CODEX_HOME=/tmp/fbn-codex codex plugin add fbn@flock
PI_CODING_AGENT_DIR=/tmp/fbn-pi pi install /path/to/copy
```

Update pi packages with `pi update --extensions`; plain `pi update` updates pi itself.

## Claude chat skill build

```bash
python3 claude/build_skill.py
```

Output: ignored `output/build/fbn-session-analysis-chat.zip`, for upload to Claude chat or Cowork, or extraction into a Claude Code skills folder where the plugin can't be used. The builder combines `claude/fbn-session-analysis-chat/`, the three shared analysis prompts and the canonical `fbn/` runtime. Never commit the archive. `--check` builds in a temporary folder; `tests/claude/` runs the helper from source and from an extracted bundle outside the checkout.

## Fictional hosted build

```bash
python3 scripts/build_hosted.py
python3 -m unittest tests.integration.test_hosted -v
```

The builder recreates ignored `public/` from the shared asset map and injects `web/shared/hosted.js`. It publishes browser assets only. `api/demo.py` reconstructs one visitor's fictional captured-task state in a temporary database. It never reads personal sources or starts analytics. Browser-selected summaries stay in page memory; reviews are downloaded rather than saved by the hosted service.

`vercel.json` and `.vercelignore` exclude local data, environment files, output, tests, user documents and summary-skill instructions. Changes to those rules need review alongside the build. Git ignore rules alone do not control deployment uploads.

The recorded project is `https://fbn-demo.vercel.app`. Inspect the live linked project before any separately authorised deployment. Repository CI checks Python 3.9 and 3.12; it does not deploy. A successful local check or committed source does not establish that CI ran or the website was updated.

## Protected read-only snapshot

Use `--restricted-submissions` to freeze the same batch used by the local summary, saved analysis and dashboard screens. The export includes validated restricted records, their embedded reviews and date windows calculated for the export day. It assigns neutral session labels and verifies file hashes. Detailed conversations, raw logs, captured tasks and the local database stay outside this export.

~~~bash
python3 scripts/export_snapshot.py --restricted-submissions --output data/local/hosted-snapshots/NEW-EXPORT
python3 scripts/stage_snapshot.py --snapshot data/local/hosted-snapshots/NEW-EXPORT --output data/local/hosted-snapshots/NEW-STAGE
~~~

The legacy export mode exports selected, analytics-eligible summaries and exact-source human reviews, the validated latest saved analytics, and the captured-task dashboard projection. The two cohorts remain separate. Summaries load individually. Shared files may differ from their originals only when an explicit, source-hash-pinned redaction rule is supplied. The manifest records original and shared hashes and the approved changes. A pattern scan can identify known credential formats but cannot prove that an export is safe to share.

Keep the export, redaction configuration, and stage in ignored `data/local/hosted-snapshots/`. Before each export, inspect the selection, review matching and intended sharing scope; audit the content for credentials. The redaction configuration is local and pins exact source hashes, locations and counts. A changed source causes the export to fail until the new version is reviewed and its rules explicitly updated. Never silently remove additional evidence.

```bash
python3 scripts/export_snapshot.py --output data/local/hosted-snapshots/NEW-SNAPSHOT --redaction-config data/local/hosted-snapshots/approved-redactions.json
python3 scripts/stage_snapshot.py --snapshot data/local/hosted-snapshots/NEW-SNAPSHOT --output data/local/hosted-snapshots/NEW-STAGE
```

Both destination paths must be new. The first command prints counts and writes a manifest, audit, selected summaries and projections locally. The second builds the browser assets and a static-only Vercel output using the locally linked project's identifiers. No application API functions are included. Inspect the inventory and audit before uploading. Verify Vercel Authentication with All Deployments and the shareable-link flow, including direct static-file requests, before deploying personal data. A paused response by itself does not establish authentication. Follow the requested pause and sharing constraints; do not switch to a public production URL. `vercel deploy --prebuilt --cwd data/local/hosted-snapshots/NEW-STAGE` deploys a preview only when that step is explicitly authorized and protection has been verified. A production release is a separate, explicitly authorized action.

A snapshot never synchronizes automatically. To refresh, repeat source review, export, audit, staging and protection verification, then deploy the new snapshot. Link holders can download and retain everything they can view.

## Source-only restructure verification

The previous complete source is Git commit `03a3214`. Existing private paths and record formats remain unchanged. Verify review persistence, selection/revision matching, analytics freshness and saved-result loading, dashboard separation of captured tasks and session analysis, and the fictional hosted build after shared-path changes. Test fixtures must not modify the active personal library or source logs.
