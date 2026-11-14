---
name: fbn-session-analysis-dsh
description: Summarize the current DeepSeek Harness Desktop conversation with FBN or analyse an explicitly selected DSH session-log ZIP.
---

# FBN Session Analysis from DeepSeek Harness Desktop

## Glossary

- FBN means FLock Benchmark Network.
- DSH means DeepSeek Harness Desktop, the application that records the conversation.
- Session log means the structured record in the ZIP archive downloaded by DSH.
- Evaluator means the configured model that writes the summary and assessment.
- Restricted report means the local FBN result with analysis, usage and optional feedback.

## Summarise this conversation

Have the user enter `/fbn-summary` directly in this conversation. The command binds to the receiving session and includes only turns that ended before invocation. Use `/fbn-summary --preview` for a preview without saving, or `/fbn-summary --output-directory /absolute/path` to save in the requested directory. The command asks three feedback questions in the same conversation. Explicit skips are allowed. Dismissal defers the save. Report only the restricted result, save location and recorded work-token count, labelled partial when applicable.

If the command is unavailable or the session cannot be verified, report that and direct the user to the DSH setup in the checkout's usage guide. A reference to another session in the conversation is part of the evidence. The command's receiving session is the only source for a current-session run.

## Analyse a selected export

For an explicitly selected saved session, use the ZIP from **Download session log** or `/export`. Run `python3 -m fbn session-analysis --source-harness dsh --session-file EXPORT_FILE` from the configured absolute FBN checkout. The batch path saves a restricted report by default. Feedback can be added later in FBN's Task Summary reviewer. Both stages use the evaluator configured in FBN, independent of DSH's recorded work model.
