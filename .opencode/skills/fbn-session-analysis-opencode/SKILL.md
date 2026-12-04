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
- Choice form means a host-rendered prompt with selectable answer options, rather than a question list in chat text.
- Work tokens are the model usage recorded for the original conversation.
- An OpenCode variant is a named model setting. Reasoning effort is the configured level of reasoning.
- Invocation controller means the shared executable code that owns the current run, feedback and publication.
- TypeScript entry point means `.opencode/extensions/fbn-session-analysis.ts`, the registered server launcher. MCP means Model Context Protocol, the tool interface connecting OpenCode to that server.

## Summarise this conversation

Call `fbn_summarize_current_session` directly from this conversation. OpenCode Desktop supplies its ID to the tool. The tool uses the turns that closed before this call and excludes the active turn.

The registered server starts through `.opencode/extensions/fbn-session-analysis.ts` and delegates to the canonical Python workflow. Registration and runtime requirements belong to the checkout's usage guide. Do not launch a second server through the shell as part of this invocation.

The arguments control only saving. Pass the user's absolute destination directory as `output_directory` when supplied. Pass `no_save: true` for an explicit preview-only request. Otherwise use the default destination.

The tool must use the shared invocation controller and open one native OpenCode choice form in this conversation with all three feedback questions. Each question must have these selectable options, in this order:

1. **Will I use this result?** Yes / No / Skip.
2. **Was I happy with the work?** Positive / Neutral / Negative / Skip.
3. **Did the result actually work?** 1 / 2 / 3 / 4 / 5 / Skip; 1 means did not work and 5 means fully worked.

These answers concern the original work, not the analysis invocation. Let the form collect the user's explicit selections and return the final result before reporting completion. A created form or accepted tool request is not evidence that the user saw or answered it. Do not infer answers from a preselected option, elapsed time, automatic outcomes or the assistant's own judgment.

The choice form is required. Do not replace it with a plain-text question list, a typed-rating interview or another feedback channel unless the user explicitly requests that override. Do not display automatic outcome verdicts or ask a separate interview before the form. Missing, dismissed, unsupported or invisible forms, incomplete answers, interruption and connection loss leave feedback pending or defer publication; they never mean Skip or a successful save. If the user reports that the selectable options are not visible, stop and report the prompt-display problem instead of claiming that a visible form is waiting. Only an explicit Skip selection may leave a question unanswered.

The tool re-exports the same session before saving and verifies the selected work did not change. Later conversation activity remains outside the original cutoff. Interruption cancels the active run, including evaluation and any pending form; a previously committed save remains committed.

Use this tool for the whole run. Never delegate the call, export through the shell, list sessions, or use an ID found in messages, examples or tool output. An earlier reference to another conversation is evidence within this conversation. It is never a source selection.

If the tool is unavailable, the session cannot be verified, or no previous turn has closed, stop and report that condition. For a summary of a different conversation, ask the user to invoke the skill there. Present the restricted submission and its save location if available.

Report the recorded work-token total from `work_usage.total_tokens`. Label it partial when `work_usage.partial` is true and a total is available. If the total is null, report it as unavailable.

The submission preserves the OpenCode `variant`. If the export lacks a valid reasoning effort, the submission uses a recognized variant such as `max` as the original work's `reasoning_effort`. Reasoning effort is `unknown` when neither field supplies a recognized level. Report the saved work setting separately from the evaluator's reasoning effort.
