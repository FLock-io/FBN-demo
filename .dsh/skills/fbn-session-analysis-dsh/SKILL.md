---
name: fbn-session-analysis-dsh
description: Summarize the current DeepSeek Harness Desktop conversation with FBN or analyse an explicitly selected DSH session-log ZIP.
---

# FBN Session Analysis from DeepSeek Harness Desktop

## Glossary

- Upload fingerprint means the value that identifies the exact report covered by the user’s upload choice.
- FBN means FLock Benchmark Network.
- DSH means DeepSeek Harness Desktop, the application that records the conversation.
- Session log means the structured record in the ZIP archive downloaded by DSH.
- Evaluator means the configured model that writes the summary and assessment.
- Restricted report means the local FBN result with analysis, usage and optional feedback.
- Cutoff means the native command event or compatibility invocation turn before which work is selected. The report covers earlier ended turns.
- Checkpoint means a fingerprint of the selected conversation and its frozen events.
- Native command means code registered with DSH that runs directly for the receiving conversation, without model-driven orchestration.
- Native adapter means the small executable bridge between DSH's command/session/question interfaces and FBN's shared workflow.
- Choice form means a host-rendered prompt with selectable answer options, rather than a question list in chat text. `ask_user_question` means DSH's built-in tool for presenting those prompts.
- Bash means DSH's built-in shell execution tool. JSON means structured text records; `null` means deliberately unanswered feedback.
- SEQ means the cutoff's event sequence number. SHA256 means the content digest used to verify the selected prefix.
- Upload block means the `upload` object in a finished result: what happened to the saved report under the user's upload mode (ask, auto or never), or the one upload question to ask next. Upload service means the FBN service that stores restricted reports sent with the user's own API key.

## Native current-conversation command

The preferred direct entrypoint, when the FBN native adapter is registered, is `/fbn-session-analysis`. Add `no-save` for a preview or an absolute directory for a restricted report there. The adapter obtains the exact receiving session and command boundary, runs the shared evaluator workflow, presents the three questions together in one native choice form, verifies the same source prefix and publishes the restricted result. It owns cancellation and answer mapping; it does not add a model conversation turn.

Setup belongs to the checkout's usage guide. Do not imitate this native command through Bash, select another log or reconstruct a native source from chat text. If this compatibility skill is already invoked, follow the helper path below; do not interrupt the requested work to demand plugin installation or another invocation. Both paths use the same canonical analysis engine and pinned evaluator.

## Compatibility: summarise this conversation

Use the current conversation unless the user explicitly selects an existing saved export. Run the helper in this conversation's built-in Bash tool. Resolve the absolute FBN checkout from the real path of this skill file: the checkout is three directories above the skill folder (verify README.md and fbn/session_analysis/dsh_skill.py exist there). For a linked skill, resolve the link first. Use that checkout as the working directory for both commands.

```bash
python3 -B -m fbn.session_analysis.dsh_skill inspect
```

Use the same output option for `inspect` and `run`: pass `--preview` for preview-only requests or `--output-directory /absolute/path` for a requested save folder. The helper verifies the local log and checks the report folder and, in auto mode, upload history write access before returning feedback questions. If it returns `ready`, keep its exact `cutoff` and `checkpoint`. If it reports `output_permission_denied`, tell the user DSH could not write to the selected folder. Offer a writable location or a preview and let the user choose. For upload_history_permission_denied explain that FBN cannot write its local upload history. Offer preview or an approved permission correction; do not broaden it. For no_eligible_work say there is no completed task to review yet. For other failures report the returned code and failed stage if available. Use neither IDs from chat text nor another log to recover from a source error.

The native command and compatibility path both require a host-rendered choice form. In the compatibility path, ask the three returned questions together with DSH's built-in `ask_user_question` tool. Each question must have these selectable options, in this order:

1. **Will I use this result?** Yes / No / Skip.
2. **Was I happy with the work?** Positive / Neutral / Negative / Skip.
3. **Did the result actually work?** 1 / 2 / 3 / 4 / 5 / Skip; 1 means did not work and 5 means fully worked.

Explain that the answers concern the original work, not the analysis invocation. Map reuse to true/false, satisfaction to positive/neutral/negative and whether it worked to a score from 1 through 5. An explicit Skip selection maps to null; all three explicit Skip selections map to JSON `null`. An ordinary request to skip ratings, including a skip preference in the invocation, still requires the selectable form. Bypass that form only when the user explicitly requests bypassing the form itself. Do not infer answers from a preselected option, elapsed time, automatic outcomes or the assistant's own judgment.

Do not replace the required choice form with a plain-text question list, a typed-rating interview or another feedback channel unless the user explicitly requests that override. A created form or accepted tool request is not proof that the user saw or answered it. Missing, dismissed, unsupported or invisible forms and incomplete answers leave feedback pending or defer the run; do not invoke `run` or report a successful save. If the user reports that the options are not visible, stop and report the prompt-display problem instead of claiming that a visible form is waiting. Dismissal and silence never mean Skip.

For the effectiveness question (`worked_score`), copy the numeric choices from `inspect` into the tool's `options` list in the same order and append Skip. Before sending, check that the choice labels are exactly `1`, `2`, `3`, `4`, `5`, `Skip` in that order, so DSH's numbered shortcuts match the scores. Translate the descriptions if needed; keep 1 as “did not work” and 5 as “fully worked.” These are ordered ratings, so do not move a suggested or middle score to the top.

```bash
python3 -B -m fbn.session_analysis.dsh_skill run --cutoff SEQ --checkpoint SHA256 --feedback-json '{"will_use":true,"happy_with_work":"neutral","worked_score":4}'
```

Use those example values only as the argument shape. Supply the user's actual answers or explicit skip. If Bash returns a background job ID while the evaluator runs, wait for it with DSH's job output tool. Report the restricted result, save location when available and recorded work-token count, labelled partial when applicable.

Then handle the result's `upload` block. If its status is `awaiting_decision` or `setup_required`, ask `upload.question` with `ask_user_question`: show its `detail` and offer exactly its answer labels, in order. After an explicit selection, run from the same checkout:

```bash
python3 -B -m fbn upload decide --file UPLOAD_FILE --field QUESTION_FIELD --value ANSWER_VALUE --fingerprint FINGERPRINT
```

For each upload choice or retry, copy `FINGERPRINT` from the original `upload.fingerprint`. Never calculate a replacement. Stop and request a fresh review if a question or retry lacks that fingerprint, the fingerprint changes, or the helper reports `submission_changed`. Use `upload.file`, the question's `field` and the selected answer's `value`. If the printed block carries another question (choosing "Ask me each time" is followed by the question for this report), ask it the same way. A dismissed or unanswered question is not an answer: do not run the command, and report that nothing was uploaded. Report the final status in one line. For `setup_incomplete` or `unauthorized`, tell the user to run `python3 -m fbn login` in their own terminal, in the FBN checkout: it connects their account in the browser. Never ask for, accept or repeat an API key in chat. The native `/fbn-session-analysis` command asks these questions itself.

## Analyse a selected export

For an explicitly selected saved session, use the ZIP from **Download session log** or `/export`. Run `python3 -m fbn session-analysis --source-harness dsh --session-file EXPORT_FILE` from the configured absolute FBN checkout. The batch path saves a restricted report by default. Feedback can be added later in FBN's Task Summary reviewer. Both stages use the evaluator configured in FBN, independent of DSH's recorded work model.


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
If the response was lost, say "upload unconfirmed". Retry only when the
helper offers recovery and the user explicitly agrees. From the same
checkout, use `python3 -m fbn upload retry FILE --fingerprint FINGERPRINT`
with the original `upload.file` and `upload.fingerprint`. Quote the path
safely. If either value is missing or changed, or the helper reports
`submission_changed` or `upload_mode_changed`, stop for a fresh review.
Never substitute `send`, recalculate the fingerprint or rerun evaluation.
A duplicate response with a receipt confirms that same record and revision.
