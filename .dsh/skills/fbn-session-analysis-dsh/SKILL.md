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
- Cutoff means the event that started this invocation turn. The report covers earlier ended turns.
- Checkpoint means a fingerprint of the selected conversation and its frozen events.

## Summarise this conversation

Use the current conversation unless the user explicitly selects an existing saved export. Run the helper in this conversation's built-in Bash tool. Resolve the absolute FBN checkout from the real path of this skill file: the checkout is three directories above the skill folder. For a linked skill, resolve the link first. Use that checkout as the working directory for both commands.

```bash
python3 -B -m fbn.session_analysis.dsh_skill inspect
```

Use the same output option for `inspect` and `run`: pass `--preview` for preview-only requests or `--output-directory /absolute/path` for a requested save folder. The helper verifies the local log and checks write access before returning feedback questions. If it returns `ready`, keep its exact `cutoff` and `checkpoint`. If it reports `output_permission_denied`, tell the user DSH could not write to the selected folder. Offer a writable location or a preview and let the user choose. For other failures report the returned code and failed stage if available. Use neither IDs from chat text nor another log to recover from a source error.

Ask the three returned questions together with DSH's built-in `ask_user_question` tool. Map reuse to true/false, satisfaction to positive/neutral/negative and whether it worked to a score from 1 through 5. An explicitly skipped question maps to null. If the user expressly skips all feedback, including in the invocation, use JSON `null`. Dismissal or absence of an answer defers the run.

For the effectiveness question (`worked_score`), copy the numeric choices from `inspect` into the tool's `options` list in the same order. Before sending, check that the choice labels are exactly `1`, `2`, `3`, `4`, `5` in that order, so DSH's numbered shortcuts match the scores. Translate the descriptions if needed; keep 1 as “did not work” and 5 as “fully worked.” These are ordered ratings, so do not move a suggested or middle score to the top. If you include a Skip choice, put it after 5.

```bash
python3 -B -m fbn.session_analysis.dsh_skill run --cutoff SEQ --checkpoint SHA256 --feedback-json '{"will_use":true,"happy_with_work":"neutral","worked_score":4}'
```

Use those example values only as the argument shape. Supply the user's actual answers or explicit skip. If Bash returns a background job ID while the evaluator runs, wait for it with DSH's job output tool. Report the restricted result, save location when available and recorded work-token count, labelled partial when applicable.

## Analyse a selected export

For an explicitly selected saved session, use the ZIP from **Download session log** or `/export`. Run `python3 -m fbn session-analysis --source-harness dsh --session-file EXPORT_FILE` from the configured absolute FBN checkout. The batch path saves a restricted report by default. Feedback can be added later in FBN's Task Summary reviewer. Both stages use the evaluator configured in FBN, independent of DSH's recorded work model.
