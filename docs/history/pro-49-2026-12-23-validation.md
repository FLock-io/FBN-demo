# PRO-49 installation and recovery validation — 23 December 2026

## Scope

Local-only work in branch `fix/pro-49-install-reliability`, based on
`7f231ba` (PR #14 on origin/main), with the AI-assisted installation guide
and compatible README edits carried forward from `feat/ai-assisted-installation`.
The original installation worktree and user settings were not changed.
No commit, push, deployment, real provider evaluation, or production report
upload. The user explicitly chose offline validation.

## Changes

- Common save preflight verifies the report destination and, in auto mode,
  upload history write access. DSH checks at inspect and run; preview remains
  possible when history is blocked.
- Remote receipt handling is independent of the ledger. A known accepted
  report keeps its saved filename, record ID, revision and receipt even if the
  local write fails. Missing confirmation is unconfirmed, not a definitive
  failure. Recovery sends the exact saved record and revision. A duplicate
  response confirms that same record; no new model run.
- A deterministic `scripts/install_session_skill.py` selects the app-specific
  link, scope, and real source. Existing links are idempotent; conflict handling
  is explicit. Removal only affects the exact verified shortcut. OpenCode's
  dedicated link is independent of the generic Codex link.
- Setup guide now groups scope, upload connection/mode, save location and
  unresolved runtime choices; allows reopening the confirmation, distinguishes
  local key presence from verification, uses browser login or terminal key
  entry, and sets local-only to never instead of preserving an old auto mode.
  Use plain language, a short status, and one next step after installation.
  Separate provider requests from report uploads, explicit feedback from
  automated outcomes, coverage counts from source completeness, and configured
  model from attested identity. A later explicit invocation of completed work
  in an installation chat is distinct from automatic analysis during setup.

## Offline harness matrix

| Harness / installed version | Installation | Discovery and invocation | Evaluation / save | Recovery |
|---|---|---|---|---|
| Codex CLI 0.165.0; ChatGPT Mac 26.1218.42203 | Clean, repeat, user and project scope using isolated profiles | Real app-server returned exactly one enabled linked skill (`fbn:fbn-session-analysis`, pluginId null); the actual linked launcher inspected a fictional log, zero evaluator requests. Still discovered after removing OpenCode link. | Existing controlled local-skill tests exercise grouped feedback, explicit skip, preview, save, invalid feedback, permission failure, source changes and cancellation. | Shared fake-service upload tests; live model identity and production receipt not tested. |
| OpenCode Desktop 2.4.4 | Dedicated install using the new installer, fresh/repeat and scoped paths; shared Codex link preserved | Real installed Desktop runtime with isolated settings discovered the dedicated skill and executed its local shell helper without an MCP server. | Fixture evaluator: answered and skip each saved one report; preview saved none; dismissal, interruption, timeout and shutdown deferred, permission failure stopped before publication. Concurrent form isolation verified. | Same-record retry exercised against fake service only. |
| DeepSeek Harness Desktop 0.2.2-rc.5 | Dedicated desktop compatibility link installed into isolated profile; fresh/repeat and scoped paths | Actual linked compatibility path inspected a fictional DSH log and returned ready; native installed DSH CLI fixture profile also tested. | Native fixture cases: permission stopped before feedback/evaluation, answered/skip/save/concurrent succeeded as expected, dismiss/cancel/shutdown did not publish. Compatibility tests exercised grouped feedback, preview and save. | Simulated initial history denial, late history failure after fake acceptance, lost/malformed response, and exact saved record replay; one evaluation (evidence + assessment), one report, same record/revision on duplicate acknowledgement. |

No real personal histories were selected. Fixture answers were synthetic test
data, not human feedback from the user. No real service calls or model identity
assertions were made. The exact AI-agent conversational prompt and live GUI
first-run interaction remain unverified; installed runtime and shell
entrypoint checks are stronger than path existence but do not establish GUI
form rendering or live provider access.

## Reproducible checks

- `python3 -m unittest tests.integration.test_install_session_skill -v`
- `python3 scripts/smoke_installation.py`
- `python3 scripts/smoke_opencode.py --fixture-evaluator`
- `python3 -m tests.session_analysis.dsh_runtime_smoke --timeout 120` with
  isolated `FBN_CONFIG_DIR`, mode never, no FBN_API_KEY and closed loopback URL.
- `python3 -m unittest tests.session_analysis.test_upload tests.session_analysis.test_dsh_skill -v`
- `python3 scripts/check.py`, with temporary config and loopback-only fake services.

The full check passed 608 Python tests, 112 JavaScript tests, bundle and
repository privacy checks; focused installation/invocation checks and native
discovery reran after the final small guard changes. Current production
record existence, deduplication of the two historical distinct records,
provider access/identity, and an actual service receipt are deliberately not
verified. Do not close those acceptance criteria or reconcile production
records from offline evidence.
