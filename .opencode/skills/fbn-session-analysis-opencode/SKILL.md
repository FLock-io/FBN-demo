---
name: fbn-session-analysis-opencode
description: Summarise the current OpenCode Desktop conversation through FBN and collect feedback in that conversation.
---

# FBN Session Analysis from OpenCode Desktop

## Glossary

- FBN means FLock Benchmark Network.
- Session means the conversation in which the user invokes the skill.
- `fbn_summarize_current_session` is the local tool that gets the session ID from OpenCode Desktop and runs FBN.
- OpenCode Go is the model provider used for the FBN stages.
- Evaluator means the configured model runner that summarises and assesses the session.
- Restricted submission means the validated FBN record prepared for review without the detailed transcript.
- Feedback means the user's answers about reuse, satisfaction and whether the original work succeeded.
- Work tokens are the model usage recorded for the original conversation.
- An OpenCode variant is a named model setting. Reasoning effort is the configured level of reasoning.

## Summarise this conversation

Call `fbn_summarize_current_session` directly from this conversation. OpenCode Desktop supplies its ID to the tool. The tool uses the turns that closed before this call and excludes the active turn.

The arguments control only saving. Pass the user's absolute destination directory as `output_directory` when supplied. Pass `no_save: true` for an explicit preview-only request. Otherwise use the default destination.

The tool opens one OpenCode form in this conversation with all three feedback questions. Let it collect the user's answers and return the final result before reporting completion. The user can skip any question. If the user dismisses the form or the tool cannot present it, report the deferred run.

Use this tool for the whole run. Never delegate the call, export through the shell, list sessions, or use an ID found in messages, examples or tool output. An earlier reference to another conversation is evidence within this conversation. It is never a source selection.

If the tool is unavailable, the session cannot be verified, or no previous turn has closed, stop and report that condition. For a summary of a different conversation, ask the user to invoke the skill there. Present the restricted submission and its save location if available.

Report the recorded work-token total from `work_usage.total_tokens`. Label it partial when `work_usage.partial` is true and a total is available. If the total is null, report it as unavailable.

The submission preserves the OpenCode `variant`. If the export lacks a valid reasoning effort, the submission uses a recognized variant such as `max` as the original work's `reasoning_effort`. Reasoning effort is `unknown` when neither field supplies a recognized level. Report the saved work setting separately from the evaluator's reasoning effort.
