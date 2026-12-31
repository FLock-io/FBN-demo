# Install FBN in this coding app

## Glossary

- **FBN** is FLock Benchmark Network. Its skill or plugin reviews completed work.
- **Antigravity** is Google's desktop coding app. **agy** is its command-line
  client. A generated skill names the exact checkout's session and upload launchers.
- **Coding app** (harness) is where you did the work; **evaluator** is the
  separately configured model/provider FBN uses to review it.
- **Preview** evaluates without saving or uploading a report. **Report** means
  the validated local result (developer schema: `fbn-session-submission-1`).
- An **upload fingerprint** identifies the complete report and revision reviewed for upload.
- **Upload mode**: `ask` before sharing each saved report, `auto` automatically
  shares saved reports, `never` keeps reports local and suppresses prompts.

## Instructions for the coding agent

Copy the short instruction from README.md or give the following directly to
the coding app you want to set up. Do not change other apps.

```text
Set up FBN for this coding app only. Identify it and its supported evaluator,
check my current setup, ask for one grouped confirmation, then install and
verify. Do not review unrelated conversations, change permissions, use paid
services without consent or share reports during setup.

1. Identify the app and check prerequisites before changing anything.
Use the host's trusted runtime context. If unclear, ask which app and machine.
Record app version and exact FBN checkout branch/commit. If I specify a checkout
or revision, verify it and use it throughout. Otherwise reuse the official
repo https://github.com/FLock-io/FBN-demo or obtain it outside unrelated
projects. Do not switch to an experimental branch unless explicitly asked.
Check Python 3.9+, any app-specific requirements, and existing installations.
Read the matching README/usage instructions, config.py and models.json.
Do not read or print credentials or full settings files. Use safe account
status or model listings, not private conversation history.

For Codex and Pi the pinned evaluator is gpt-6-luna, medium via signed-in
Codex CLI; Codex working model is separate. OpenCode Desktop and DeepSeek
Harness Desktop (DSH) require deepseek-v4.1-flash, high via OpenCode Go.
Live Claude Code uses its own session log and in-context evaluation. For
Antigravity App on macOS, check that this checkout has the dedicated installer
and evaluator. Check for the signed-in agy client in the app's environment
(FBN_AGY_EXECUTABLE, PATH or ~/.local/bin/agy) and Google AI plan access to
gemini-4-hydrogen-medium. The client may retain its own history even for
previews. Never substitute a model/provider or edit profiles to
make a check pass. If access is unclear, label it unverified; a configured
model name or login does not establish it. State possible charges separately.

2. Inspect the exact app-specific installation, upload and save settings.
For Codex, OpenCode Desktop, DSH and Antigravity checkout installations run from the
verified repo:
  python3 scripts/install_session_skill.py inspect --harness APP --scope user
Use APP=codex, opencode, dsh or antigravity. For one project use --scope project --project
/absolute/project. The helper reports the actual installation folder, source
and whether it is installed/conflicting. OpenCode must use its dedicated
fbn-session-analysis-opencode skill even when a shared Codex or Claude skill
is also visible. Never install or remove OpenCode via the generic Codex
shortcut. If using a plugin as documented in README, verify the existing
plugin instead of also installing a linked skill.

For Antigravity, inspect user and intended project scopes for duplicate or
stale skills. If the same command is available from both, resolve which one
the app loads before installing. Never switch checkouts silently.

Run python3 -m fbn upload status to see current settings safely. A stored key
is not proof the service accepts it. If auto-upload is chosen, run
python3 -m fbn upload check-history before any saved evaluation. The actual
app runtime must be able to write both the report folder and the upload history
folder. In DSH workspace-write mode, choose a writable workspace output or
preview if blocked. Do not broaden access automatically.

3. Present a single short confirmation, grouped for this app only.
- Installation scope: "across all my projects", "this project only" or
  "make no changes". Identify the installation folder in ordinary language.
  Explain shared discovery and any existing conflicting FBN shortcut before
  changing it. Clarify which apps/settings would be affected.
- Upload connection: connect/replace in my own browser or terminal at
  https://benchmark.flock.io/, keep existing key (local validity only), or
  keep reports local only. Never request keys in chat. Choose ask, auto or
  never; local-only/skip connection means never, even if an old key and auto
  mode remain. No changes until I confirm; if I want to keep settings intact,
  explain that auto may upload and use preview only until consent.
- Save location and any missing runtime details: default or approved writable
  folder, evaluator access/cost or unknown. Explain preview sends selected work
  to the evaluator provider; it does not save or upload a report. Reports
  shared with FBN include evaluation results, usage counts, dates and feedback,
  not conversation text, quotes, file paths or exact timestamps. They are
  linked to the account owning the key. Users cannot self-delete uploaded reports.
  Existing upload settings are shared between apps if using the same config
  folder; do not silently change them.

If the grouped form is dismissed, invisible or I ask to see it again, reopen
the same choices; no changes until I explicitly answer. Don't assume consent
from silence, tool success or prior settings.

4. Install the approved app and configure only my chosen settings.
Use the inspected route for this checkout:
  python3 scripts/install_session_skill.py install --harness APP --scope user
For one project use --scope project --project /absolute/project. Only after
explicit approval of a stale app-specific shortcut add --replace-link.
Antigravity uses fbn/session_analysis/skill/scripts/install_antigravity.py
through the helper. It generates a skill with absolute paths for the chosen
checkout. Keep that checkout in place. Never use --replace-link for this app.
If inspection reports a conflict, preserve the existing installation and stop.
For different_checkout_or_edited_skill, compare the reported folder with the
original checkout. Offer to use the original installer for removal only if
it still recognises the exact skill and I approve. If unavailable, ask me to
review and move the old folder aside before a fresh installation. Never
delete a modified skill or extra files.
A conflict with a regular file/directory is a blocker, not permission to
overwrite it. For Codex a linked skill and a plugin must not both be active;
never touch a different app's installation. Resolve helpers from the actual
selected skill/checkout, not from the current project or generic shortcut.

For a new connection use python3 -m fbn login --mode CHOSEN_MODE from the
checkout in my own terminal/browser. If browser login is unavailable, use
python3 -m fbn upload setup --mode CHOSEN_MODE in my own terminal to enter the
key from https://benchmark.flock.io/. With explicit replacement consent use
login --new --mode CHOSEN_MODE; never open multiple login attempts.
If keeping an existing key, verify it only with consent by running
python3 -m fbn upload verify (checks the configured service without changing
the key). Set the chosen mode with python3 -m fbn upload mode MODE.
For local-only/skip explicitly set mode never with my approval, even if a
key remains, and confirm with upload status. Do not remove or revoke keys.
If I decline changing shared auto mode, preview only. Report stored vs verified
key separately and re-read status after any change.

5. Verify installation and give one next step, not a second evaluation.
Inspect the exact selected skill and its real source/launcher after install.
Use this app's discoverable command (reload the app/workspace if necessary):
  Codex: select the discovered FBN skill ($fbn-session-analysis or
  $fbn:fbn-session-analysis depending on the runtime; verify its source)
  OpenCode Desktop: @fbn-session-analysis-opencode
  DSH Desktop: fbn-session-analysis-dsh (select it or invoke the skill)
  Antigravity App: /fbn-session-analysis-antigravity
For Antigravity, repeat the install helper's inspect command for the chosen
scope. Require installed and confirm the command in the app comes from the
reported folder. If unavailable after reload, report discovery as unverified.
For an approved preview use the slash command with --no-save-submission
in the original test chat. Follow its native three-question form and permission
instructions. Never pass a transcript path or invent a checkpoint.
Check helper discovery and prerequisites without selecting any private log.
Use the current-session --inspect/inspect --preview only from a fresh test
conversation with completed fictional work. For DSH check output and history
from the actual app sandbox before a saved run. If the error is
output_permission_denied or upload_history_permission_denied, offer a writable
location, authorised permission correction, or preview; never widen it.
no_eligible_work means "There's no completed task to review yet"; complete
a harmless task first. It is not a permission error.

End with installation result, short settings summary, pending checks, and ONE
app-specific next action: open a new conversation, complete a harmless task,
then request a preview. No default dashboard link, uninstall command, closing
feedback question or "skill repoint" jargon. Give those instructions when asked.
Do not evaluate the installation conversation automatically. If I later
explicitly request evaluation of completed work in that conversation, treat it
as a separate invocation with a new cutoff excluding the active analysis turn.
For the installation acceptance test use a fresh conversation.

6. Only with consent, test preview, local save and upload separately.
Before each first live test explain what the evaluator receives and usage
cost/unknowns. Let me answer or skip the three feedback choices myself.
Show user feedback separately from automated assessment; an unknown automated
outcome does not mean I did not give feedback. Explain coverage using
quality.inspected_message_count, retained_message_count and
excluded_message_count when present. Do not label all conversation history
complete just because retained messages were reviewed. Show model access,
requested evaluator profile and actual model identity (reported_match or
unverified) separately; never claim identity from a configured name.

Only after preview and explicit save/upload consent, check upload mode
immediately before a saved test, because auto sends as soon as it saves.
A successful result, local report and service confirmation are distinct.
If an upload fails or its confirmation/history is missing, preserve the
saved path, record ID, revision and any received receipt. Never evaluate
again to repair an upload. If receipt confirmed but history not recorded,
report the receipt and incomplete local history. If confirmation is lost,
say "upload unconfirmed". After fixing permissions or the connection,
retry only if offered by the helper and explicitly approved by the user.
From the same checkout, run
python3 -m fbn upload retry EXACT_SAVED_FILE --fingerprint FINGERPRINT
using the original upload.file and upload.fingerprint. Quote the path safely.
Stop for a fresh review if either value is missing or changed, or if the
helper reports submission_changed or upload_mode_changed. Preserve the
user's latest setting. Never substitute send or calculate a new fingerprint.
A duplicate acknowledgement with a receipt confirms that revision.
Do not re-evaluate, recreate or submit an alternate report on retry.

Report each check as verified, failed, skipped or unverified: installation,
command discovery, model access/identity, evaluation, local save, service
confirmation and local upload history. Do not report end-to-end success unless
each applicable check is verified. Use "report" in user-facing explanations.
```

The local installer helper never changes model, upload or app settings. To
undo its exact checkout link or unmodified generated Antigravity skill when requested, run the same command with
`remove` instead of `install`; it refuses unrelated or changed shortcuts.
For plugin installations follow the host's own plugin management instructions.
