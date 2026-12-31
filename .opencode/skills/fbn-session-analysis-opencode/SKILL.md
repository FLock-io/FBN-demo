---
name: fbn-session-analysis-opencode
description: Summarise the current OpenCode Desktop conversation through FBN and collect feedback in that conversation.
---

# FBN Session Analysis from OpenCode Desktop

## Glossary

- FBN means FLock Benchmark Network.
- The upload fingerprint identifies the exact report and revision reviewed for upload.
- Session means the conversation in which the user invokes this skill.
- `OPENCODE_SESSION_ID` is the runtime session identifier OpenCode Desktop injects into its built-in `shell` tool environment.
- Local launcher means `fbn/session_analysis/skill/scripts/fbn_opencode_session.py`, the Python helper that reads `OPENCODE_SESSION_ID`, exports the session, runs FBN and opens the native feedback form.
- OpenCode Go is the model provider used for the FBN evaluator stages.
- Evaluator means the configured model runner that summarises and assesses the session.
- Restricted submission means the validated FBN record prepared for review without the detailed transcript.
- Feedback means the user's answers about reuse, satisfaction and whether the original work succeeded.
- Choice form means a host-rendered prompt with selectable answer options, rather than a question list in chat text.
- Work tokens are the model usage recorded for the original conversation.
- An OpenCode variant is a named model setting. Reasoning effort is the configured level of reasoning.
- Invocation controller means the shared executable code that owns the current run, feedback and publication.
- Upload block means the `upload` object in the helper's result: what happened to the saved report under the user's upload mode (ask, auto or never). Upload service means the FBN service that stores restricted reports sent with the user's own API key.

## Summarise this conversation

Use only this dedicated OpenCode skill, never the generic Codex shortcut. Run the local FBN OpenCode helper directly from this conversation using OpenCode's built-in `shell` tool (with `timeout: 1800000`). No MCP server or OpenCode plugin registration is needed.

Resolve the absolute FBN checkout from the real path of this skill file (for a symlinked skill, resolve the symlink first): the checkout root is three directories above this skill folder (verify README.md and fbn/session_analysis/skill/scripts/fbn_opencode_session.py exist there). Run:

```bash
python3 -B /resolved/checkout/fbn/session_analysis/skill/scripts/fbn_opencode_session.py
```

OpenCode Desktop supplies `OPENCODE_SESSION_ID` automatically in the shell environment. The helper reads that ID, exports the current conversation from the active OpenCode Desktop service, freezes all turns that closed before this call and excludes the active turn.

Arguments control only saving and labeling:
- Pass `--no-save-submission` for an explicit preview-only request.
- Pass `--output-directory /absolute/path` when the user supplies an explicit absolute destination directory.
- Pass `--session-name LABEL` only when the user supplies a descriptive filename label.
- Otherwise run with no arguments to save to the default dated folder.

The helper uses the shared invocation controller and opens one native OpenCode grouped choice form in this conversation with all three feedback questions in this exact order:

1. **Will I use this result?** Yes / No / Skip.
2. **Was I happy with the work?** Positive / Neutral / Negative / Skip.
3. **Did the result actually work?** 1 / 2 / 3 / 4 / 5 / Skip; 1 means did not work and 5 means fully worked.

These answers concern the original work, not the analysis invocation. Wait for the `shell` command to finish and return its JSON output before reporting completion (if OpenCode moves a long-running shell call to the background, wait for it to finish rather than starting a second run). Do not ask a separate plain-text interview, typed-rating prompt, or extra question tool call before or instead of the helper's native choice form unless the user explicitly requests that override. Do not display automatic outcome verdicts before the user submits or explicitly skips the form.

Missing, dismissed, unsupported or invisible forms, incomplete answers, interruption and connection loss leave feedback pending or defer publication; they never mean Skip or a successful save. If the user reports that the selectable options are not visible, stop and report the prompt-display problem instead of claiming that a visible form is waiting. Only an explicit Skip selection may leave a question unanswered.

The helper re-exports the same session before saving and verifies the selected work did not change. Later conversation activity remains outside the original cutoff. Interruption cancels the active run, including evaluation and any pending form; a previously committed save remains committed.

Use this single helper for the whole run. Never delegate the call to a subagent, pass a session ID as an argument, export through a separate CLI command, list sessions, or use an ID found in messages, examples or tool output. An earlier reference to another conversation is evidence within this conversation, never a source selection.

If `OPENCODE_SESSION_ID` or the local service is unavailable, the session cannot be verified, or no previous turn has closed, stop and report that condition. For a summary of a different conversation, ask the user to invoke `@fbn-session-analysis-opencode` there. Present the restricted submission and its save location if available.

After saving, the helper itself applies the user's upload mode: it may open one more native form asking whether to upload this summary, or, the first time, which upload mode to use. Do not ask these questions yourself and do not run upload commands. Report the result's `upload` block in one line: `uploaded` with its `receipt_id`, `duplicate`, `declined`, `off`, `no_answer` (the form was dismissed, so nothing was sent), or another status code. For `setup_incomplete` or `unauthorized`, tell the user to run `python3 -m fbn login` in their own terminal, in the FBN checkout: it connects their account in the browser. Never ask for, accept or repeat an API key in chat.

Report the recorded work-token total from `work_usage.total_tokens`. Label it partial when `work_usage.partial` is true and a total is available. If the total is null, report it as unavailable.

The submission preserves the OpenCode `variant`. If the export lacks a valid reasoning effort, the submission uses a recognized variant such as `max` as the original work's `reasoning_effort`. Reasoning effort is `unknown` when neither field supplies a recognized level. Report the saved work setting separately from the evaluator's reasoning effort.


## Report and recover

Use "report" in user-facing explanations. Report actual user feedback separately
from automated outcomes, and explain partial coverage using the retained,
inspected and excluded message counts when available. Do not treat unknown
automated outcomes as absence of user feedback or a requested model as verified
model identity. Preview sends selected work to the evaluator provider and may
consume usage, but saves/uploads no report. Do not evaluate installation chats
automatically; a later explicit request to analyse completed work is a new run.

If local history could not be recorded, retain the saved path, record ID,
revision and any service receipt. Explain what the service confirmed.
If the response was lost, say "upload unconfirmed". When the helper offers
recovery and the user explicitly agrees, show them this command to run
in their own terminal from the same checkout.

```sh
python3 -m fbn upload retry FILE --fingerprint FINGERPRINT
```

Use the original `upload.file` and `upload.fingerprint`. Quote the path safely. If either value is missing or changed, or the helper reports
`submission_changed` or `upload_mode_changed`, stop for a fresh review.
Never substitute `send`, recalculate the fingerprint or rerun evaluation.
A duplicate response with a receipt confirms that same record and revision.
