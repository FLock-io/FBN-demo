# Antigravity session analysis implementation plan

**Proposal · 12 December 2026 · Branch `antigravity-implementation` · Baseline `15b83a9`**

## Glossary

- **FBN** means FLock Benchmark Network. A **harness** is the app where the work happened. The target is Google Antigravity App on macOS. Codex, OpenCode Desktop and DeepSeek Harness Desktop (**DSH**) are existing integrations.
- A **session** is one conversation. A **turn** starts with a user request and ends when the agent finishes or stops. The **cutoff** marks the start of the request to analyse the session. The **prefix** is the part before that cutoff.
- A **skill** is a set of instructions the app can invoke. A **hook** runs code at a host event. An **adapter** connects an app to FBN. **Binding** means proving which conversation and invocation called the adapter using information supplied by the app.
- **JSON** is a structured text format. **JSONL** stores one JSON record per line. A **transcript** is the app's event log. A **fingerprint** is a digest used to detect changes. A **fixture** is fictional test input.
- The **work model** performed the original task. The **evaluator** independently extracts evidence and assesses outcomes. **OpenCode Go** is the evaluator service used by the OpenCode and DSH integrations.
- A **restricted submission** is FBN's validated report of approved labels, dates, counts and optional ratings. A **private archive** also contains detailed evidence. **Publication** here means finishing a local save. **Upload** is a separate action that sends a restricted report to the FBN service.
- **Batch** analyses selected saved files without asking questions. **Live** analyses the conversation where the skill was invoked. **MCP** means Model Context Protocol, a way for an app to call a local tool.

## Outcome and scope

In an Antigravity conversation, the user invokes `/fbn-session-analysis-antigravity`, rates the original work in one form, then receives a validated report and its local save location. A preview request returns the same restricted result without saving or uploading. The saved file opens in Task Summary, Task Analytics and the dashboard without starting another evaluation.

Build **one Antigravity reader and two ways to use it**. Deliver explicit-file batch analysis first, then the current-conversation skill. Batch is independently useful, but the integration is complete only when the live flow works in the app. Keep the existing Python engine, three browser views and report format. Leave Antigravity's separate command-line client, standalone editor, remote conversations, automatic background collection and a new evaluator integration outside this first release.

| Existing implementation | Reuse for Antigravity |
|---|---|
| [Codex context](../../fbn/session_analysis/codex_context.py) | Match the exact conversation, exclude the invocation and recheck the same earlier work before saving. |
| [DSH compatibility skill](../../fbn/session_analysis/dsh_skill.py) | Inspect first, collect explicit choices, then run against the frozen selection. This avoids requiring a terminal to stay open while the user answers. |
| [OpenCode helper](../../fbn/session_analysis/opencode_skill.py) | Use the shared live reader, run controller, independent evaluator, cancellation and post-save upload handling. |

## 1. Verify the app before committing to a launch mechanism

The installed app reports version **2.39.0**. Google's [skill guide](https://antigravity.google/docs/skills/) describes workspace and global skills and manual slash invocation. Its [hook reference](https://antigravity.google/docs/hooks/) documents `conversationId`, `transcriptPath`, `toolCall.id` and `stepIdx` for `PreToolUse`, and lists a multi-question `ask_question` tool. These are candidates to test. A hook receiving metadata does not prove a shell command receives it, or that a step index equals a transcript line number.

Use a disposable workspace with **two fictional chats open in the same folder**. Give each a different first task, then submit the same analysis request in both. Run without an evaluator, report save or upload.

- [ ] Verify skill discovery, explicit invocation, available shell context and hook delivery. Record field names and pass/fail observations only. Check which fields distinguish the parent chat, an auxiliary agent, a resumed chat and two calls in one turn.
- [ ] Match transcript events to a known sequence of user requests, tool calls, final replies, interruptions and a repeated FBN run. Check whether the invocation is visible before the helper starts, whether earlier rows change, and how the host reports missing history. Identify which model, timing and token fields are actually available.
- [ ] Render all three questions below in a single `ask_question` call. Verify the six choices for the last question, explicit submission, individual Skip, all Skip, dismissal and cancellation. Confirm what the helper can receive after the form closes.
- [ ] Check normal workspace permissions, output outside the workspace, long-running commands, cancellation and shutdown. Record the host version, selected route, limits and reproducible fictional cases in a dated note under `docs/history/`.

**Route decision.** Prefer a skill and Python launcher when the shell supplies reliable current-chat identity and the transcript proves the invocation boundary. Otherwise test a narrowly scoped `PreToolUse` hook paired with a dedicated FBN tool. Correlate the trusted hook event with that exact tool call, for example through a single-use reference issued by an in-memory MCP helper. Verify that the host can deliver and consume the reference, reject replay and expire unused references. Preserve ordinary permission prompts. Implement only the route that passes.

**Exit condition.** The same chat must be recoverable before and after feedback without accepting a model-selected path or identifier. Never choose the newest file, match prompt text alone or infer identity from the workspace. If binding or the grouped form cannot be demonstrated, continue the batch work and record the specific live limitation. Do not silently analyse another source or treat a missing form as consent.

## 2. Build the reader and batch path

Paths below are relative to [fbn/session_analysis/](../../fbn/session_analysis/) unless otherwise indicated.

- [ ] Add `capture/antigravity.py` and hand-written fixtures under `tests/session_analysis/fixtures/`. Read the verified transcript format as bounded, read-only JSONL. Return the existing in-memory session summary with `configuration.harness.name = "antigravity"`, stable message references, turn boundaries, configuration segments, usage and coverage. Use the same parser for selected files and frozen live prefixes.
- [ ] Preserve original user instructions, follow-ups and visible agent replies. Exclude hidden reasoning, injected instructions, tool arguments, attachment bytes, unrelated child conversations and FBN control turns, including prior ratings and upload decisions. Keep supported tool counts. Preserve genuine work discussing FBN. Mark incomplete coverage and missing counts explicitly. Never infer past models from the current hook's model or count unavailable tokens as zero.
- [ ] In `input.py` dispatch explicitly to the reader before the Codex fallback. Reuse bounded stable reads, normalization and eligible-work fingerprints. Defer unfinished final work, ambiguous boundaries, malformed or oversized inputs and empty eligible sessions with content-free error codes. Distinguish a proven interrupted turn from an unfinished write.
- [ ] Extend `cli.py` with `--source-harness antigravity` for batch files and lists. Limit directory selection to the verified transcript pattern. Reject file-based attempts to claim a live binding. Cover `prepare`, preview, default save, explicit destination, validation, feedback revision and optional private archive reuse. In `workflow.py` include the new source in evaluator checks, archive revision handling and safe filename selection.
- [ ] In `config.py` map the new source to the existing OpenCode Go profile in [models.json](../../fbn/session_analysis/skill/models.json). **Proposed default** is `deepseek-v4.1-flash` with high reasoning for both stages, matching DSH and OpenCode. Reuse `transports/opencode_go.py` and its `FBN_OPENCODE_GO_API_KEY` environment setting. Stop on missing access or a reported model mismatch. Keep the work model and its usage separate from evaluator metadata.
- [ ] Add `antigravity` to `WORK_HARNESSES` in `submission.py` and synchronize the embedded schema in [review.js](../../web/task-summary/review.js). Retain `fbn-session-submission-1` and its existing restrictions. Test the overall setup and each model segment. Keep `gemini-cli` distinct. Check the upload service's validator separately for the new value before claiming compatibility.

**Proposed batch commands** after implementation. Set `TRANSCRIPT` to a completed fictional transcript and run from the repository root. The first command checks configuration only. Reserve the second for an authorized live evaluator check. Preview disables saving but still sends eligible dialogue to the configured evaluator.

```bash
python3 -m fbn session-analysis --source-harness antigravity --mode batch \
  --session-file "$TRANSCRIPT" --operation prepare
python3 -m fbn session-analysis --source-harness antigravity --mode batch \
  --session-file "$TRANSCRIPT" --no-save-submission
```

**Exit condition.** A fictional two-turn file yields exactly two work turns, zero feedback prompts and no invented usage. A saved version passes Python and browser validation. Existing reports still open. The same transcript cannot be mistaken for a Codex session.

## 3. Add current-conversation analysis and feedback

- [ ] Add `antigravity_context.py` for the verified binding and `antigravity_skill.py` for orchestration. Add the thin launcher `skill/scripts/fbn_antigravity_session.py` for the shell route, or the verified tool entry for the hook route. Extend `live_input.py` to permit `antigravity`. Supply a `LiveSessionInput` reader and adapter version to `InvocationController`, which calls `run_session_analysis` once.
- [ ] **Inspect.** Verify the parent session and transcript location, freeze the start of the invocation turn, and check output permissions with `preflight_output` before evaluation. Return only neutral progress, the questions and an opaque reference to the selection. For separate shell calls use a fingerprint recomputed from trusted context, frozen work, boundary and output options. Keep raw identifiers and paths out of the handoff. An inspection alone must never call a model or publish a report.
- [ ] **Ask once.** Use the shared questions in `workflow.py` in one visible form, including for previews. Withhold automatic verdicts. Pass only the submitted choices to the controller's feedback handler, without a second interview.

| Question about the original work | Ordered single-choice options | Stored field |
|---|---|---|
| Will I use this result? | Yes / No / Skip | `will_use` as true, false or null |
| Was I happy with the work? | Positive / Neutral / Negative / Skip | `happy_with_work` as a lowercase label or null |
| Did the result actually work? | 1 / 2 / 3 / 4 / 5 / Skip | `worked_score` from 1 (did not work) to 5 (fully worked), or null |

Only deliberate Skip leaves a field unanswered. All three skipped means explicit null feedback. Silence, dismissal, timeout, invisible choices or an incomplete reply leave the run pending or deferred without a save. Never select defaults on the user's behalf.

- [ ] **Run and verify.** Rebind to the same invocation after feedback, verify the selection before evaluation, then reread the same prefix at the workflow's publication check. Allow later appends outside the cutoff. Block changed earlier work, session switches, replaced sources or a changed destination. Test duplicate calls across separate processes, since the controller's active-run set is process-local. Cancel owned work on interruption and prevent a second save after a completed run.
- [ ] **Save and optionally upload.** Use `OutputPolicy` with a generic `antigravity` label and random suffix under `data/local/task-summary-YYYY-MM-DD/` using Asia/Shanghai dates. Support a requested absolute directory and `--no-save-submission`. Keep private archives off by default. Never write to source logs. Restrict previews and reports to validated fields. Keep narratives, exact times, source identities and raw errors out of reports.
- [ ] Call the existing `upload.after_save` after a successful save. Relay setup or per-report choices through the host and use the existing `upload decide` command. Respect ask, auto and never. Dismissal means no upload. Batch requires explicit `--upload`. Preserve the local report on rejection or outage. Never ask for credentials in chat.

**Exit condition.** With original turns A and B, invocation C and feedback D, both live and batch analysis of the original work include only A and B. A later append is harmless. Editing A before publication blocks the save. Running FBN again leaves C and D out of the work count.

## 4. Package, document and verify

- [ ] Keep the short host instructions in `integrations/antigravity/skills/fbn-session-analysis-antigravity/SKILL.md`. Document linking the folder into `.agents/skills/` or `~/.gemini/config/skills/` after verifying discovery. The repository privacy scanner treats `.agents/` as private. Keep personal configuration out of source control, preserve existing hooks and document removal. Exclude new integration resources from hosted deployment.
- [ ] Update the canonical skill and its in-session reference, README harness table, usage, architecture and development guides. Explain installation, evaluator data transfer even in preview mode, permission failures and recovery. Check [build_skill.py](../../scripts/build_skill.py) for required resources. Retain one canonical skill in the portable archive and test the extracted launcher from outside the checkout.
- [ ] Add focused reader, context, skill and integration tests under `tests/session_analysis/`. Extend [restricted reviewer tests](../../tests/task_summary/restricted_review.test.cjs) and verify the saved file in all three views. Use temporary folders, fictional inputs, a simulated evaluator and isolated upload settings with a local fake service. Follow the isolation setup in [development.md](../development.md) for focused tests too. Never contact the production upload service in tests.

| Test case | Required evidence |
|---|---|
| Two chats, same request, different work | Each run captures only its own chat. Missing or conflicting identity stops before evaluation. |
| Mixed models, partial logs, retries, tool calls | Correct segments and counts, no duplication, explicit unknowns, no sensitive fixture markers in public output. |
| Submit, partial Skip, all Skip, dismiss, cancel | Exact saved values for submitted forms. No publication for abandoned forms. No automatic outcomes shown early. |
| Denied folder, unavailable evaluator, changed prefix, duplicate or stale response | No unintended file or upload. Denied output causes zero evaluator calls. |
| Preview, normal save, archive, upload failure | Preview leaves no report. Archive requires separate opt-in. Failed upload leaves the validated local file intact. |
| Existing harnesses and old reports | Existing commands, browser review, feedback revisions and portable bundle still pass. |

Run focused checks during development, then run the full repository checks before handoff.

```bash
python3 -m unittest discover -s tests/session_analysis -p 'test_antigravity*.py' -v
node --test tests/task_summary/restricted_review.test.cjs
python3 scripts/check.py
git diff --check
```

**Completion evidence.** Record separate results for automated fixtures, a rendered Antigravity App run with a simulated evaluator, and an explicitly authorized real evaluator run on fictional work. Include app version, install route, observed form behavior, save/preview results and outstanding limits. A passing parser test cannot establish live integration. If the live check fails, keep the verified batch route available and mark current-conversation support experimental. Removing the skill link and any FBN-only hook or tool registration must leave existing reports and other integrations intact.
