# Antigravity implementation and verification · 12 December 2026

## Glossary

- FBN means FLock Benchmark Network. A harness is the app hosting a conversation. DSH means DeepSeek Harness Desktop.
- Antigravity is Google's desktop app. A skill is a set of host instructions. An alias is the installed skill pointing to the bundled Python commands. A hook runs code at a host event.
- A turn is a user request and the work that follows it. The cutoff is the start of the analysis request. A checkpoint ties earlier work to a specific invocation and output choice.
- The Antigravity command-line interface (CLI), named `agy`, is Google’s client for running Gemini with the shared Google sign-in. OpenCode Go ran the earlier independent evaluator. It first extracts evidence, then assesses the outcome. The work model performed the original task.
- A fixture is fictional input. Live analysis starts inside the chat. Batch analysis reads explicitly selected files.
- JSON is a structured text format. JSONL stores one JSON record per line. A restricted submission is a validated report containing only allowed fields. A portable bundle is the independently runnable ZIP archive.

## Progress checklist

- [x] Read the 12 December implementation plan, instructions and four guides. Confirm the branch and installed app version.
- [x] Check the host's skill, identity, transcript and question capabilities.
- [x] Implement capture and selected-file analysis.
- [x] Check the live binding, feedback and publication path.
- [x] Verify the evaluator, isolated upload, saved reports and browser views.
- [x] Verify extracted distribution and document setup and recovery.
- [x] Run regression and privacy checks and record remaining limits.

## Outcome

### Updated evaluator and authentication

Both Antigravity evaluation stages now use Gemini 4 Hydrogen with medium reasoning. The [current setup instructions](../usage.md#antigravity-app) cover the signed-in Antigravity CLI. Google documents [shared local authentication](https://antigravity.google/docs/install/?tab=cli) and the [headless model selector](https://antigravity.google/docs/cli/headless/). FBN delegates authentication to the Google client. It does not extract tokens, require a developer key or fall back to OpenCode Go.

- Installed Google's signed `agy` 1.5.30 executable on macOS after checking its release checksum and code signature. The client reused the existing sign-in and listed `gemini-4-hydrogen-medium`. Shell and App settings were left unchanged.
- Ran an extracted bundle on the fictional two-turn counter fixture through the real signed-in client. The evidence and assessment commands independently reported `gemini-4-hydrogen-medium` and succeeded on their first attempts. The restricted preview passed validation. No FBN report was saved or uploaded. This was an independent evaluator test outside the desktop App. The earlier desktop tests below used DeepSeek.
- Each call uses an empty temporary working directory, strict session permissions, disabled slash expansion, a separate client conversation and structured input through a pipe. FBN checks the returned model, effort, session and structured answer. In the two observed runs, the CLI removed the targeted evaluator conversations from its saved list but retained their local transcript files. This can happen for previews too. Old reports from the two App runs still validated.
- The updated route is implemented in `transports/gemini.py` and `skill/models.json` under `fbn/session_analysis/`. It reuses the controlled process lifecycle in `transports/memory_codex.py`. The browser schema accepts both evaluator identities. `tests/session_analysis/test_gemini_transport.py` covers the client protocol and safe cleanup.

The updated regression suite passed 627 Python and 110 JavaScript tests, including the browser schema checks. The privacy scan returned zero findings and the rebuilt portable archive matched its source files.

### Earlier App verification with DeepSeek

On branch `antigravity-implementation`, two new fictional conversations in Antigravity App 2.39.0 on macOS each produced a valid `fbn-session-submission-1` report using the real evaluator. Both saved reports loaded together in all three browser views. A separate in-app preview used a simulated evaluator. No test submission went to the production upload service.

Antigravity shares the current-chat workflow, three ratings, validation, preview, saving, upload decisions and selected-file analysis with Codex, OpenCode and DSH. In these earlier runs, its evaluator matched OpenCode and DSH. Codex defaults to `gpt-6-luna` with medium reasoning. Antigravity presents one question per page within a single submitted form.

## Actual app and host behavior

Google documents [skill discovery](https://antigravity.google/docs/skills/), [tool hooks](https://antigravity.google/docs/hooks/) and [terminal permissions](https://antigravity.google/docs/sandbox/). The installed app and fictional commands established the following behavior.

- A disposable profile started with empty storage. For signed-in model access, the tests used two new projectless chats in the running app. They shared the same no-project context. Each had a different fictional arithmetic task. Selecting the same slash skill after switching between chats retained the correct task in each. Neither the working directory nor the newest file determined the choice.
- The test used the installer in a temporary workspace, then a temporary global copy of the alias for the projectless chats. Its launcher passed through a test wrapper that isolated upload settings, disabled sending and invoked the extracted runtime. The slash picker discovered the alias. The test alias was removed after its contents were checked and the disposable profile was closed. The two fictional chats remain. No hook or persistent permission change was made.
- The shell supplied `ANTIGRAVITY_CONVERSATION_ID`, `ANTIGRAVITY_APP_DATA_DIR` and `ANTIGRAVITY_SOURCE_METADATA`. A conversation required matching conversation, root and tool identities. The two step indexes agreed and identified the pending command result, one after the recorded launcher call. This distinguished inspection from execution in the same turn. The parent shell met the plan's requirements, so no hook was installed or exercised.
- The reader removes App metadata from the original request and excludes internal reasoning, attachments, tool arguments, results and previous review turns. Inspection freezes the work before the invoking user request. The helper rechecks the source and destination at execution and before saving. Later appends leave the selected work unchanged. A short-lived empty marker blocks duplicate execution across processes.
- In this version, command arguments and questionnaire arrays can arrive as JSON-encoded strings. The completed result contained three numbered answers. Short interactions sometimes omitted the duration line. Early probes stopped safely on these differences. Both variants now have regression tests.
- A single `ask_question` call showed three pages with 3, 4 and 6 ordered FBN options. The first two choices advanced the form. The last page required Submit. The app also offers navigation Skip and free-text Other. Use the **Skip radio option** for an unanswered rating. The recorded result identifies labels only, so identical text entered under Other cannot be distinguished. Unrecognized or incomplete responses defer the run.
- Cancelling the native questionnaire in a probe recorded a cancelled result without answers. Stopping an earlier unsuccessful command left no report. Missing or dismissed answers, conflicting child identity, denied folders, cancellation during evaluation and changed inputs were also tested with simulated host events. A live child agent and forced termination during a paid model request were not exercised.
- The initial restricted evaluator command returned `model_access_denied` without a save. One-time permission for the exact command allowed the configured evaluator to run. Long-running commands returned a running status followed by a host completion event. No permanent permissions were granted.

## Evaluator and report evidence

| Run | Feedback | Result |
|---|---|---|
| Actual App, real evaluator, first fictional task | Yes / Skip / 5 | One turn, two retained messages, one reviewed report. Satisfaction stayed unanswered. |
| Actual App, real evaluator, second fictional task | Skip / Skip / Skip | One turn, two retained messages, one report with null feedback. |
| Actual App, simulated evaluator, second task repeated | No / Neutral / 3 | Preview completed with `not_saved`. No report file or upload. |
| Extracted bundle, real evaluator, fictional batch fixture | No prompt | Both stages and local validation completed in 53.13 seconds. Missing token measurements stayed null. |

Each saved App report recorded two model requests through OpenCode Go. Both stages requested `deepseek-v4.1-flash` with high reasoning. The returned model name matched. Reasoning effort is recorded as requested and the provider's implementation was not independently audited. Validation excluded fictional task markers, source paths and host identifiers.

The original work model was `gemini-4-neon-high`. Its provider and reasoning setting remained unknown. The first report had 18,638 input tokens, zero cached and 88 output. The second had 2,243 fresh plus 16,390 cached input tokens, giving 18,633 inclusive input and 96 output. Both marked usage partial, leaving reasoning and total counts unknown. An earlier batch attempt correctly stopped when implementation files changed during evaluation. The stable extracted bundle completed.

## Rendered browser and isolated service checks

Chromium opened copies of the two reports on an isolated local server. Task Summary showed two submissions, one reviewed, and preselected Yes and 5 for the reviewed file. Task Analytics showed two sessions, one review and unknown reasoning. The dashboard showed two turns, one review, one positive reuse answer out of one and a worked score of 5 out of 5. Skipped satisfaction contributed no votes. No page raised a JavaScript error. A separate run also loaded the fictional batch report with unknown work model.

A local fake upload service accepted the exact restricted record and separately returned an authorization failure. Both left the saved file intact. Tests also covered preview, upload failure after saving, duplicate processes, archive reuse, feedback revision, changed destinations and model failure. The production validator was unavailable for inspection. Confirm that its allowed harness names include `antigravity` before enabling cloud uploads. No live upload compatibility claim is made.

## Files changed

| Area | Added or modified files |
|---|---|
| Capture and live workflow | New `fbn/session_analysis/capture/antigravity.py`, `antigravity_context.py` and `antigravity_skill.py`. Shared changes in `cli.py`, `config.py`, `input.py`, `live_input.py`, `workflow.py` and `submission.py` in the session analysis package. |
| Host and distribution | New `integrations/antigravity/skills/fbn-session-analysis-antigravity/SKILL.md`, `skill/scripts/fbn_antigravity_session.py` and `skill/scripts/install_antigravity.py`. Updated `skill/SKILL.md`, `skill/references/in-session.md`, `scripts/build_skill.py` and `.vercelignore`. |
| Browser and tests | Updated `web/task-summary/review.js` and `tests/task_summary/restricted_review.test.cjs`. Added five `tests/session_analysis/test_antigravity_*.py` files and `tests/session_analysis/fixtures/antigravity/transcript.jsonl`. |
| Guides | Updated `README.md`, `docs/usage.md`, `docs/architecture.md`, `docs/development.md` and added this report. |

## Distribution and regression checks

The [installation and recovery instructions](../usage.md#antigravity-app) cover workspace and global installation, preview, batch input and removal. The [architecture guide](../architecture.md#antigravity-integration) describes the adapter. The portable archive includes one canonical skill and the host template. The workflow requires no new runtime dependencies.

After the live runs, the reader was tightened for historical control replies, incomplete counts and stable archive reuse. The launcher also rechecks redirected output paths. The final extracted adapter was installed outside the checkout and replayed offline against the three original fictional command boundaries with their recorded checkpoints. It reproduced the selected work, ratings and measured usage of the saved reports. This replay did not call the evaluator again.

| Command | Result |
|---|---|
| `python3 -m unittest discover -s tests/session_analysis -p 'test_antigravity*.py' -v` | 60 passed |
| `node --test tests/task_summary/restricted_review.test.cjs` | 7 passed |
| `python3 scripts/check.py` | 618 Python and 109 JavaScript tests passed, both archive checks and syntax checks passed |
| `python3 scripts/check_repository_privacy.py` | Zero findings |
| `python3 scripts/build_skill.py --check` and `python3 scripts/build_skill.py` | Verified and rebuilt the portable archive |
| `git diff --check` | Passed |

The supported scope is local parent conversations on the tested App version. Missing host metadata, unsupported or incomplete transcript content and unexpected questionnaire formats defer analysis. Repeat the [verification procedure](../development.md#antigravity-verification) when upgrading the App. Review the host adapter and the service's accepted harness names before merging. Existing proposals are outside the implementation change.
