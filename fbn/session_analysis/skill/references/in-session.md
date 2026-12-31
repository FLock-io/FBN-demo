# In-session feedback handoff

## Glossary

- An upload fingerprint identifies the exact report covered by the user’s upload choice.
- Antigravity CLI is Google’s command-line client, named `agy`. Antigravity evaluates through its signed-in Google AI plan with `--model gemini-4-hydrogen-medium`.
- Antigravity App is Google's desktop agent. `run_command` is its shell tool and `ask_question` presents grouped choices. A checkpoint identifies the frozen input and destination.
- In-session: invocation inside the source conversation being analysed.
- Cutoff: the instant before the invocation begins, expressed as an ISO 8601 timestamp such as `2026-01-01T12:00:00Z`.
- Standard input: the running process's input stream.
- JSON: structured text values. `null`: an explicitly unanswered value or skipped feedback.
- Preview: the validated restricted submission, excluding detailed conversation and narrative.
- Local launcher: the skill's Python helper, run by the invoking conversation's own shell tool.
- Runtime identity: the current-chat identifier supplied to the shell by Codex. MCP: Model Context Protocol, used only by the optional registered tool integration.
- `exec_command` / `write_stdin`: Codex shell tools for starting a process and sending it input. `tty: true` opens a persistent terminal with its input stream kept open.
- `functions.exec`: a tool wrapper that can call the shell tool from JavaScript in some Codex clients.
- Choice prompt: a host-rendered form with selectable answer options. `request_user_input_async`: Codex's built-in tool for dispatching such prompts and receiving explicit answers later.
- Upload service: the FBN service that stores restricted submissions sent with the person's API key. Upload mode: the person's own setting, `ask`, `auto` or `never`, kept outside the checkout.
- Upload block: the `upload` object in a finished result, stating what happened to the saved submission or which single question to ask next.

## Antigravity App

Use `/fbn-session-analysis-antigravity` in a local parent conversation. The installed alias points to `scripts/fbn_antigravity_session.py`. Use one standalone `python3` command with that launcher and `inspect` in the host’s `run_command` tool. Carry through `--no-save-submission` for preview or `--output-directory` with a requested absolute path. Earlier dialogue goes through the signed-in Antigravity CLI even for previews. The CLI can create its own history even for previews. FBN attempts to clean up only its newly created evaluator sessions through `agy conversations clean`. In testing, the CLI retained local transcripts after cleanup. Both stages pin `--model gemini-4-hydrogen-medium` for Gemini 4 Hydrogen with medium reasoning. Use the signed-in `agy` client for both App and batch analysis. Google’s client handles credentials and there is no model fallback.

Only on `ready`, send the returned `questions` unchanged to a single `ask_question` call. Explain the score endpoints and the explicit Skip option. Wait for all three selections and submission. On dismissal, timeout, interruption or invisible choices, stop. Otherwise call the same launcher with `run --checkpoint CHECKPOINT` and the same output flags. The helper reads the submitted choices from the app’s recorded result. Never pass ratings, paths to transcripts or identity overrides. Wait for final completion, including any asynchronous command. Use the upload question instructions below after a successful save only.

## Current Codex conversation: local launcher

Start this helper from the invoking conversation's own shell tool. Use `exec_command` with `tty: true` and a short initial `yield_time_ms` such as 1000, then retain the returned `session_id`. A default non-terminal process closes standard input and cannot complete the feedback handoff.

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_codex_session.py"
```

`FBN_SKILL_DIR` is this skill's actual directory after resolving any symbolic link. The helper reads `CODEX_THREAD_ID` itself, resolves exactly one matching transcript and checks its header. It excludes the whole active invocation turn, keeps that boundary fixed while feedback adds later turns, and revalidates the original prefix before saving. It rejects missing or ambiguous identity, subagent sources and unavailable invocation boundaries. It never selects another conversation. Run in the parent chat; do not have a child worker locate its own session.

Use a standalone command with the resolved absolute helper path. When the shell is exposed through `functions.exec`, keep the wrapper to `text(await tools.exec_command({...}));` or `await tools.exec_command({...});`, with literal command/options. Later capture recognises these actual local-launcher calls and excludes their control dialogue. Inspection probes, code discussion, and commands hidden in computed scripts are not classified as launcher runs.

This route needs Python 3.9+ and an authenticated Codex evaluator. It requires no MCP server or hook configuration and works outside the FBN checkout. It uses the shell's runtime identity and active transcript boundary; it does not claim the optional tool integration's independent session/turn/tool-call metadata binding.

Use `--inspect` to validate context without running an evaluator or saving a report. Use `--no-save-submission` for a preview, `--output-directory /absolute/path/to/reports` for an explicit save directory, or `--session-name LABEL` for the local filename.

The process emits progress messages and one `feedback_required` event. Present its three questions together through the required choice prompt below, then send a single newline-terminated JSON value to the same running process using `write_stdin` with the retained `session_id`. Present only its neutral work preview before feedback; wait for completion before reporting or linking a saved submission. The answer format and wait rules below apply to both local launchers.

## Explicit-file compatibility helper

For callers already holding an explicitly selected parent source and pre-invocation cutoff, start the existing helper in a persistent process with:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_session_analysis.py" \
  --mode in-session --session-file /path/to/parent-session.jsonl \
  --cutoff-at PRE_INVOCATION_TIMESTAMP --feedback-stdin
```

Restricted submission saving is already enabled by default; use `--session-name LABEL` for an indicative local filename or `--no-save-submission` when the user opts out. The explicit-file helper also supports `--save-private-archive`, only when the user explicitly requests detailed saving. It emits a restricted preview and one set of feedback questions, then waits in the same process.

## Feedback handoff

For Antigravity, Codex, OpenCode and DSH current-conversation runs, a structured choice prompt is required. Ask these together with explicit selectable options in the listed order:

1. **Will I use this result?** Yes / No / Skip.
2. **Was I happy with the work?** Positive / Neutral / Negative / Skip.
3. **Did the result actually work?** 1 / 2 / 3 / 4 / 5 / Skip; 1 = did not work, 5 = fully worked.

In Codex, call `request_user_input_async` with one grouped request shaped as follows, using the emitted question wording and explaining that it rates the original work:

```json
{"questions":[
  {"title":"Will I use this result?","options":["Yes","No","Skip"]},
  {"title":"Was I happy with the work?","options":["Positive","Neutral","Negative","Skip"]},
  {"title":"Did the result actually work? 1 = did not work; 5 = fully worked.","options":["1","2","3","4","5","Skip"]}
]}
```

Use another built-in choice tool only when it is supported in the current mode and can display every required option. OpenCode and native DSH adapters own their grouped forms; DSH's compatibility skill uses its built-in question tool. Never replace the form with a plain-text list or typed-rating interview unless the user explicitly requests that override. A preference to skip feedback still uses the form's Skip choices unless the user explicitly asks to bypass the form.

Wait for explicit submitted selections. An accepted tool request establishes dispatch, not that the form was visible or answered; a preselected option is not submitted automatically. If the tool is unavailable or the user reports that choices are invisible, report the prompt-display failure and leave the run pending or deferred without saving. Do not silently fall back to chat text or tell the user to look for an unavailable form. Do not infer answers from automatic assessment, silence, dismissal or timeout. Keep the process alive while answers are pending. If its feedback timeout expires, report the deferred result and absence of a save; do not imply that the expired process is still waiting. Avoid duplicate prompts during retries; resend only to repair a reported delivery failure.

### Codex local launcher and explicit-file helper

Only these standard-input flows require a JSON line. Antigravity reads its own completed questionnaire through the checkpoint described above. For a waiting standard-input process, send one line with the submitted answers.

```json
{"will_use":true,"happy_with_work":"neutral","worked_score":4}
```

Map Yes/No to true/false, satisfaction labels to lowercase values and scores to integers. Use `null` only for an explicit Skip selection; all three Skip selections map to the JSON line `null`. End-of-input or process loss is not consent to skip and must leave requested submission publication unfinished. The explicit-file `fbn_session_analysis.py` compatibility helper also accepts `--feedback-json` for answers already supplied or controlled test doubles; the Codex current-chat launcher uses standard input only. Never fabricate human ratings.

Do not end and restart the workflow merely to carry feedback through a file. The active process retains private evidence in memory; restarting requires recomputation unless the user separately requested a compatible private archive. The cutoff excludes the workflow questions, answers and worker activity from work counts and automatic evidence.

## Upload step after a saved run

A completed result carries an `upload` block. For the Codex local launcher it is in the final `completed` event's payload; for the explicit-file helper it is in the emitted result line. The optional native Codex tool, the OpenCode helper, the native DSH command and the pi command ask any upload question in their own native form; for those, only report the returned block.

When `upload.status` is `awaiting_decision` or `setup_required`, ask `upload.question` through the same kind of choice prompt as the feedback questions. Show `upload.question.detail`, and offer exactly the labels in `upload.question.answers`, in order. In Codex:

```json
{"questions":[{"title":"Upload this summary to FBN?","options":["Upload","Don't upload"]}]}
```

After an explicit selection, run the shared command with the selected answer's `value`, in the invoking conversation's shell:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_upload.py" decide --file "UPLOAD_FILE" --field QUESTION_FIELD --value ANSWER_VALUE --fingerprint FINGERPRINT
```

Use `upload.file` for `UPLOAD_FILE`. Copy `FINGERPRINT` from the original `upload.fingerprint` for every decision, including a retry after login. Never calculate a replacement. If the fingerprint is missing or changes, or the helper returns `submission_changed` or `upload_mode_changed`, stop and request a fresh review. Do not use `send` to bypass this check.

The command prints the next upload block. If that block carries a question again (choosing "Ask me each time" is followed by the share question for this report), ask it the same way. There are at most two questions. A dismissed, invisible or unanswered prompt is not an answer: do not run `decide`, and report that nothing was uploaded.

Report the final block in one line:

- `uploaded`: uploaded, with `receipt_id`. `duplicate`: already uploaded. `declined`: not uploaded, by choice. `off`: uploads are switched off. `not_saved`: a preview is never uploaded.
- `setup_incomplete` or `unauthorized`: offer to connect the person's FBN account. If they agree, run `python3 "$FBN_SKILL_DIR/scripts/fbn_upload.py" login --json` and wait for it to finish, up to five minutes. It opens the FBN site in their browser, where they sign in and approve; it needs internet access and a loopback port, so request the host's normal approval if its sandbox blocks them. Its last line has a `status` and a `message`. On `connected` or `already_connected`, use the approved retry command below for the original report. Otherwise relay the message; the report stays saved. Run `login` only when the person agrees, and never approve the page for them. Never ask for the API key in chat, never accept one, and never pass one to a command. If someone pastes a key, do not repeat it; suggest creating a new key on the FBN site.
- If `history_status` is `not_recorded`, preserve any confirmed receipt and say local upload history could not be recorded. If `confirmation` is `unconfirmed`, say the upload is unconfirmed, not that nothing was sent. If the upload history was inaccessible before sending, explain that no send was attempted.
- Report the saved location, record ID, revision and receipt independently of evaluation/upload history. Only if the helper offers a retry and the person explicitly approves, run `python3 "$FBN_SKILL_DIR/scripts/fbn_upload.py" retry "UPLOAD_FILE" --fingerprint FINGERPRINT` with the original file and fingerprint. This also applies after an approved login. A declined upload stays declined even if local history could not be recorded. Never rerun analysis or create another report to retry an upload. A duplicate acknowledgement confirms that same record and revision.
- Other definitive failures: show the status code and the next action, without inventing an explanation.

Never run `decide`, `retry` or `send` without the person's explicit selection in this conversation. The key and any service address override come only from the person's own settings or environment; `decide`, `retry` and `send` accept neither as an argument. Never choose an upload mode for the person. When they ask for one outside a run, set it with `fbn_upload.py mode ask`, `auto` or `never`; `fbn_upload.py pending` lists saved reports that aren't uploaded.
