---
name: fbn-session-analysis-antigravity
description: Analyses completed work in this Antigravity App conversation when explicitly invoked. Never use for source-code discussion or another chat.
---

# FBN session analysis

## Glossary

- FBN means FLock Benchmark Network. The evaluator uses the signed-in Antigravity CLI with `gemini-4-hydrogen` and medium reasoning for both stages.
- Antigravity CLI is Google’s command-line client, named `agy`. Google’s client handles the signed-in Google AI plan and credentials.
- `run_command` runs a shell command in the current chat. `ask_question` displays one native questionnaire. `manage_task` waits for or cancels a background command.
- The sandbox limits command access to local files and network services. `BypassSandbox: true` requests the host's ordinary permission for one command outside those limits.
- The checkpoint identifies the selected work before this request. A preview displays the restricted report without saving or uploading.
- The upload fingerprint identifies the exact report and revision covered by the upload question.
- FBN uploads send only a saved restricted report. The default destination is `https://benchmark.flock.io`. The upload helper respects the user's configured service and upload mode.

## Run in the original conversation

Google’s [CLI installation guide](https://antigravity.google/docs/install/?tab=cli) and [headless guide](https://antigravity.google/docs/cli/headless/) describe setup. The client must be signed in before running this skill. Find `agy` on `PATH` or at `~/.local/bin/agy`, or use an absolute `FBN_AGY_EXECUTABLE` override.

1. Use the parent chat's own `run_command`. Never delegate, set identity variables, find a transcript, read credentials or supply feedback yourself. Explain briefly that even a preview sends the earlier eligible dialogue through the signed-in Antigravity CLI. The CLI can create its own history even for previews. FBN attempts to clean up only its newly created evaluator sessions through `agy conversations clean`. In testing, the CLI retained local transcripts after cleanup. For the first inspection, set `BypassSandbox: true` in `run_command` to request the host's ordinary one-command permission for the exact command below. Inspection needs access to the launcher, the parent conversation records and the chosen output directory. Run this inspection once. Respect denials and existing rules, and stop if permission is denied. Never change permissions or request permanent approval. Append `--no-save-submission` for preview only, or `--output-directory '/absolute/path'` for a requested folder.

   ```sh
   python3 {{FBN_LAUNCHER}} inspect
   ```

2. Only on `ready`, call `ask_question` **once**, passing exactly the returned `questions` array unchanged. These three single-choice questions rate the original work. Explain that 1 means it did not work and 5 means it fully worked. Use the **Skip radio option** for each unanswered item and press Submit. The separate navigation Skip, Other, silence, cancellation, dismissal, missing options and partial submissions do not count. In those cases stop without saving. Never ask in plain text or infer an answer.

3. After three explicit selections and submission, run the command below once. Replace CHECKPOINT with the exact returned checkpoint and repeat the same output flags. The helper verifies the native form directly. The evaluator requires permission to run the signed-in `agy` client and access its network service. Both independent stages pin `--model gemini-4-hydrogen-medium`. Google’s client handles credentials. Never inspect authentication files or ask for a key. Missing access stops the run without fallback. Where the terminal sandbox restricts these, request the host's ordinary one-command permission for this exact run (`BypassSandbox: true` in `run_command`). Respect denials and existing rules. Never change permissions, request permanent approval or manually access secrets. Allow time for two model stages. If the command goes into the background, wait for that task with `manage_task` and cancel it if interrupted. Never start a second run.

   ```sh
   python3 {{FBN_LAUNCHER}} run --checkpoint CHECKPOINT
   ```

4. Require `complete` before reporting success. Show only the restricted submission and the returned save location when present. On any error or deferral, including inspection failure, report the error code and stop immediately. Never retry with a sandbox override. Never invent a report or substitute local evaluation.
5. Only after a save, if `upload.question` is present, use a separate native `ask_question` with its exact single-choice options. On explicit submission run `python3 {{FBN_UPLOAD}} decide --file 'SAVED_PATH' --field FIELD --value VALUE --fingerprint FINGERPRINT` with the returned file, field and corresponding value, quoting shell arguments safely. Copy `upload.fingerprint` unchanged into FINGERPRINT. If a second upload question is returned, repeat for it using the same fingerprint. Dismissal means stop. Never run `decide` without an explicit choice or with a missing or changed fingerprint. On `submission_changed` or `upload_mode_changed`, stop and explain what changed. Request a fresh review and preserve the current upload setting. Never recalculate the fingerprint or retry with a different file. Report the upload status separately. A failed upload leaves the report saved. Never ask for a key.

6. Never retry after `submission_changed` or a declined upload, even if the decline could not be recorded locally. Stop on `upload_mode_changed`. Only continue if the helper offers a retry and returns the original `upload.fingerprint` and file. If an upload was attempted without a receipt, describe it as unconfirmed. Preserve the saved file, record identifier, revision and any receipt. Report a confirmed receipt separately from a failure to record local history. After the connection or permissions are fixed, retry only with explicit approval using `python3 {{FBN_UPLOAD}} retry 'SAVED_PATH' --fingerprint FINGERPRINT` for that same unchanged report and revision. Copy FINGERPRINT unchanged from the original upload result. If the fingerprint is missing or changed, stop for a fresh review. Never substitute `send`. Never evaluate again to repair an upload.
