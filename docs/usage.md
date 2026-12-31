# Using the three components

## Glossary

- FBN: FLock Benchmark Network. Task: one objective. Session: one conversation that may contain several objectives.
- Summary: a saved record of work, configuration and usage. Reviewed feedback: human answers about that work.
- JSON / CSV: structured text records / a text table. Source hash: a fingerprint identifying exact file contents.
- Skill: reusable agent instructions and helpers. Portable bundle: a generated ZIP archive that works outside this checkout.
- Evaluator: the model chosen to interpret saved evidence. CodexBar: an optional source of account usage, separate from session records.
- Source harness means the agent environment that produced the selected session.
- Antigravity App is Google's desktop agent application. A checkpoint is the opaque reference tying feedback to the inspected work and output options.
- OpenCode Go is the model provider used to evaluate OpenCode Desktop exports.
- Antigravity CLI is Google’s command-line client, named `agy`. It runs the independent evaluator using the signed-in Google AI plan.
- Claude Code is Anthropic's coding agent; it keeps a JSONL log of each session. Plugin: this repository as installed by an agent's own plugin manager.
- Browser login: connecting this computer to an FBN account by approving it on the FBN site. Loopback: the address `127.0.0.1`, which only this computer can reach.
- DSH means DeepSeek Harness Desktop, which exports a structured session log in a ZIP archive. `DSH_HOME` selects its profile directory.
- An OpenCode variant is a named model setting. Reasoning effort is the configured level of reasoning.
- Model Context Protocol (MCP) is the interface used by the optional Codex local tool integration.
- API key: the credential used to authenticate model requests.
- Runtime binding: the host's receiving session and invocation identity, independent of model-supplied arguments. Hook: host integration invoked at a defined event. Controller: executable code managing one source-bound analysis and feedback exchange.
- SDK: software development kit, providing a host's programmatic runtime interfaces. App-server: the Codex interface used by its clients.
- TypeScript: typed JavaScript, used by the `.ts` host entry points. Node.js: the runtime executing the optional Codex entry with built-in type stripping.
- `exec_command` / `write_stdin`: Codex shell tools for starting a process and sending input. `tty: true` keeps a terminal's input open between tool calls.
- Choice prompt: a host-rendered form with selectable answer options. `request_user_input_async`: Codex's built-in choice-prompt tool.
- pi: a coding-agent harness that saves each conversation as a JSONL session file. Its branches form a tree; the last entry is the current position.
- pi extension: a TypeScript plug-in that adds a command to pi. Thinking level: pi's name for reasoning effort.
- Upload service: the FBN service that stores restricted submissions sent with a personal FBN API key. Upload mode: `ask`, `auto` or `never`, the setting deciding what happens to a saved submission.
- An upload fingerprint identifies the complete saved report covered by an upload choice.
- Upload ledger: a local list of which record revisions the service has confirmed, kept beside the upload settings rather than in summary folders.


## Unified session analysis

`fbn/session_analysis/` owns the canonical workflow. `capture/` reads source records; `summary/` preserves legacy capture/checkpoint behaviour; `analysis/` validates evidence and reduces outcomes; `transports/` executes model stages. `library.py`, `review.py`, `service.py`, `run_state.py` and `results.py` retain existing private storage responsibilities. The old forwarding packages have been removed; all callers import these maintained modules directly. The detailed legacy workflow below remains available for maintenance.

The canonical path holds detailed inputs, narrative, evidence and assessment in memory. It resolves `skill/models.json` once and uses the pinned profile for both requests. Codex sources use `gpt-6-luna` with medium reasoning via Codex. OpenCode and DSH sources use `deepseek-v4.1-flash` with high reasoning via OpenCode Go. Antigravity sources use `gemini-4-hydrogen` with medium reasoning through the signed-in Antigravity CLI. pi sources use the Codex profile. Unsupported profiles, identity mismatches and unavailable runtimes fail without fallback. No-save applies to application-managed content. The Codex evaluator launches directly with ephemeral sessions and disabled history. Codex-managed runtime files are outside this guarantee. Work-model usage and evaluator usage remain separate. The local API at `/api/session-analysis/` invokes the same workflow; job state and detailed working data remain in memory; validated restricted results save to the chosen local folder.

A restricted `fbn-session-submission-1` record contains only allowlisted labels, numbers, Shanghai calendar dates for the observed work interval, and optional structured feedback. It excludes conversation, free-text narrative, quotes, source identities, paths, hashes and exact timestamps. It is the only record the optional upload step can send (see [Uploading saved submissions](#uploading-saved-submissions)). Restricted submissions save by default under `data/local/task-summary-YYYY-MM-DD/` with a sanitized session label and random suffix. The date uses Asia/Shanghai; `--session-name` overrides the source-filename label and `--no-save-submission` disables saving. Detailed content requires an independently requested owner-only `fbn-private-session-archive-1` archive. Existing source files, reviews and databases are never migrated.

```bash
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --save-submission submission.json
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --save-private-archive private-session-archive.json
```

### Install as a plugin

Claude Code, Codex and pi can install FBN with their own plugin managers. No checkout, link or settings file is needed. Python 3.9 or later must be installed.

| Agent | Install | Start | Update |
|---|---|---|---|
| Claude Code | `/plugin install fbn --marketplace FLock-io/FBN-demo` | "Use FBN to analyse this conversation", or `/fbn:session-analysis` | `/plugin marketplace update flock`, then update `fbn` in `/plugin` |
| Codex | `codex plugin marketplace add FLock-io/FBN-demo`, then `codex plugin add fbn@flock` | `$fbn:fbn-session-analysis` (Codex never starts this skill by itself, so name it) | `codex plugin marketplace upgrade` |
| pi | `pi install git:github.com/FLock-io/FBN-demo` | `/fbn-session-analysis` | `pi update --extensions` |

In Claude Code before 2.1.275, use two commands: `/plugin marketplace add FLock-io/FBN-demo`, then `/plugin install fbn@flock`. OpenCode Desktop and DSH have no plugin; use the skills described below.

Each update replaces the installed copy, so a plugin saves reports under `~/.config/fbn/reports/task-summary-YYYY-MM-DD/` (or `FBN_CONFIG_DIR`) rather than inside itself. To see them in the browser views, choose that folder in Task Summary. Use either the plugin or a linked skill for one agent, not both.

On Windows, use `python` or `py -3` where a command here says `python3`. The pi and DSH extensions do so themselves; set `FBN_PYTHON` to choose another executable.

### Required feedback prompts

Current-conversation skills in Antigravity, Codex, OpenCode and DSH require one structured choice prompt containing all three questions. The ordered choices are Yes/No/Skip, Positive/Neutral/Negative/Skip, and 1/2/3/4/5/Skip. The score ranges from did not work to fully worked. This also applies to preview-only current-conversation runs and DSH's compatibility skill. Batch analysis and pi retain their existing interfaces.

The assistant must use the host's built-in choice tool or native form, receive explicit submitted selections and preserve Skip as a deliberate choice. Plain-text lists, assumed defaults, silence, dismissal, elapsed time and an accepted prompt request do not satisfy that requirement. Unavailable or invisible choices leave feedback pending or defer publication without a new report. Only the user's explicit request to bypass the form overrides the required interface. Native adapters validate form answers in code; local shell helpers validate answer values and rely on the skill to require the visible choice interface.

### Codex current conversation

Read and use the local `fbn/session_analysis/skill/SKILL.md` directly, or link its folder to `~/.agents/skills/fbn-session-analysis` and select the skill. Installation instructions are in the [README](../README.md#codex-use-the-local-skill). The default Codex route requires Python 3.9+ and authenticated Codex, without registering an MCP server or hook and without changing the current working project.

The invoking assistant starts the local helper through `exec_command` with `tty: true`, retains the returned process `session_id`, and uses `write_stdin` for the feedback handoff. Default closed standard input cannot complete the run:

```bash
python3 /absolute/path/to/FBN-demo/fbn/session_analysis/skill/scripts/fbn_codex_session.py
```

The helper consumes the shell's `CODEX_THREAD_ID`, checks any supplied `CODEX_SESSION_ID`, validates one exact transcript and freezes the prefix before the active invocation turn. Missing or ambiguous identity, a subagent source or an unavailable boundary stops the run. It never selects the newest file. Human feedback may append later turns without changing the frozen work. Source edits are checked again before saving.

The process emits progress and a neutral `feedback_required` event. Present the three questions together through Codex's built-in choice-prompt tool (`request_user_input_async` when available), with explicit options: Yes/No/Skip, Positive/Neutral/Negative/Skip, and 1/2/3/4/5/Skip in that order. The questions rate the original work. A plain-text question list or typed-rating fallback does not satisfy the skill contract unless the user explicitly requests that override. Forward the submitted selections as one newline-terminated JSON value to the same process: `{"will_use":true,"happy_with_work":"neutral","worked_score":4}` or `null` for all three explicit Skip selections. Missing answers and closed input defer publication. Accepted prompt dispatch is not proof of display or submission; unavailable or invisible prompts leave the run pending or deferred without saving. Keep the process alive, report an expired feedback wait accurately, and wait for its final result before reporting a save. Detailed conversation and model working data stay in memory, and automatic outcomes are withheld until feedback. The [in-session handoff](../fbn/session_analysis/skill/references/in-session.md) describes the full answer contract.

Use `--inspect` for a context-only check with no evaluator request or report save, `--no-save-submission` for a preview, `--output-directory /absolute/path/to/reports` for an explicit destination, or `--session-name LABEL` for the local filename. An extracted portable bundle provides the same helper under `scripts/fbn_codex_session.py`.

This route binds through the invoking shell's runtime identity and active transcript boundary. The optional native tool route below independently verifies session, turn and tool-call metadata and supplies its own question form. These are different integration guarantees over the same analysis engine.

#### Optional Codex native tool

The optional host entry is `.codex/extensions/fbn-session-analysis.ts`, matching Pi's existing layout. Merely checking out this folder does not register it in an application. The local skill above does not need this registration.

Register `node --experimental-strip-types /absolute/path/to/FBN-demo/.codex/extensions/fbn-session-analysis.ts` as the local MCP server named `fbn`, with the checkout as its working directory. Use Node.js 22.23+ and Python 3.9+. Register the unchanged FBN-only `PreToolUse` hook from [.codex/hooks.json](../.codex/hooks.json). The [Codex registration notes](../.codex/README.md) provide the complete server fragment. The TypeScript entry starts the existing Python backend and forwards host metadata and native forms unchanged. For an extracted bundle, use its `.codex/extensions/fbn-session-analysis.ts` and its root as the working directory; Python runtime discovery is automatic. An absolute Node executable can be used when the application does not inherit the shell's search path.

Review the exact new hook through the target client's normal hook-trust interface. A registered but untrusted hook cannot bind the current conversation. The adapter rejects that condition, missing metadata, a wrong session/turn/tool-call binding and unsupported subagent context without choosing another log. Do not use a hook-trust bypass or widen permission modes to make it run. Target versions and completed native-runtime checks are recorded in the [verification evidence](history/2026-12-02-common-harness-verification.md).

Invoke the registered `summarize_current_session` tool through the canonical skill. The model supplies only `no_save` or an absolute `output_directory`; the host supplies the source binding. The adapter captures the work before the invocation turn, asks the three native feedback questions together once and withholds automatic outcome verdicts until answers or explicit Skip. Dismissal or connection loss defers publication. The existing explicit-file helper remains a compatibility interface for callers already supplying the parent source and cutoff; it does not establish native host binding on its own.

### OpenCode current conversation

In OpenCode Desktop, invoke `@fbn-session-analysis-opencode` in the conversation you want to summarize (or point OpenCode directly at `.opencode/skills/fbn-session-analysis-opencode/SKILL.md`). The target native backend exercised during this implementation is version 2.3.2. No MCP server, plugin registration, `opencode.json` edit or Node.js runtime is required.

To install the skill globally across projects, link it into OpenCode's standard skills directory (replacing `/absolute/path/to/FBN-demo` with the checkout path):

```bash
mkdir -p ~/.config/opencode/skills
ln -s /absolute/path/to/FBN-demo/.opencode/skills/fbn-session-analysis-opencode ~/.config/opencode/skills/fbn-session-analysis-opencode
```

OpenCode Desktop also discovers skills from `.opencode/skills/` inside the checkout, `~/.agents/skills/` and `~/.claude/skills/`.

When invoked, OpenCode's built-in `shell` tool injects `OPENCODE_SESSION_ID` automatically and runs `fbn/session_analysis/skill/scripts/fbn_opencode_session.py` (with `timeout: 1800000`). The helper reads `OPENCODE_SESSION_ID`, verifies it against the active session export, and analyzes the turns completed before the invocation. It then opens one native OpenCode grouped feedback form directly in that conversation with all three questions. Submit the form to include your answers in the same restricted report. Choose Skip for individual questions or to submit without feedback. Dismissing the form defers the save. Pass `--output-directory /absolute/path` to save to an explicitly requested directory, `--no-save-submission` for a preview, or `--inspect` for a binding-only check with no evaluator calls or writes. An unavailable session, an ID mismatch, or a session with no completed turns stops the run.

The local helper uses `FBN_OPENCODE_GO_API_KEY` if set. Otherwise it uses the OpenCode Go API key already configured in Desktop. The raw export stays in memory. An extracted portable bundle provides the same helper under `scripts/fbn_opencode_session.py`.

Current-session capture, interruption monitoring and native feedback use the same authenticated running loopback service (`~/.local/state/opencode/service.json`), frozen for that invocation. The helper does not start a nested CLI exporter: on the tested host, that could recover stale tool calls and interrupt the owning conversation. Explicit saved-export batch analysis remains available.

The helper's 600-second feedback budget starts when the native form opens and is separate from bounded evaluation/export work. It re-exports the same session and cutoff before publication; later work outside that prefix is excluded, while changed earlier work prevents saving. Actual output access is checked before evaluator calls and again when publishing.

For batch analysis of a separately selected, completed OpenCode Desktop conversation, export it as native V2 JSON and run:

```bash
python3 -m fbn session-analysis --mode batch --source-harness opencode --session-file EXPORT_FILE
```

The reader uses recorded message order and turn boundaries. It retains the recorded work model, provider and variant when available. If the export lacks a valid reasoning effort, the saved report uses a recognized variant such as `max` as the work model's `reasoning_effort`. Reasoning effort is `unknown` when neither field supplies a recognized level. Set `FBN_OPENCODE_GO_API_KEY` in the environment to authenticate. The source selects the OpenCode Go evaluator automatically. The optional `--harness opencode-go` makes that selection explicit. The restricted evaluator metadata records its own requested reasoning effort and indicates whether the provider reported the expected model ID.

### Claude Code sessions

For the current session, use the plugin or the `claude/` skill. Claude assesses the work itself, so no other evaluator is needed. The helper reads the log of the session it runs in, and no other, and stops before the invocation. From the log it takes the dialogue, the model, the reasoning effort, the token counts and the timing. Claude Code's log format can change in any release: a field the reader doesn't recognise is recorded as unknown, and if the log can't be read at all, Claude uses the messages it can see and all of these stay unknown. Work done by subagents isn't counted, so tokens are then marked partial.

For batch analysis of a saved log (`~/.claude/projects/<project>/<session-id>.jsonl`, or under `CLAUDE_CONFIG_DIR`), the Codex evaluator is used:

```bash
python3 -m fbn session-analysis --mode batch --source-harness claude-code --session-file SESSION_FILE --session-name LABEL
```

Use `--session-name` because the filename is the session identifier.

### pi sessions

pi sessions are judged by the same Codex evaluator as Codex sessions (`gpt-6-luna`, medium reasoning), so Codex must be installed and signed in. pi's own model is never used for the analysis.

To analyse the current pi conversation, load the extension `.pi/extensions/fbn-session-analysis.ts`. pi discovers it automatically when it runs inside this checkout and the project is trusted. To use it in any project, install the plugin above. To use this checkout instead, add its absolute path to `~/.pi/agent/settings.json`, then run `/reload` or restart pi:

```json
{ "extensions": ["/absolute/path/to/FBN-demo/.pi/extensions/fbn-session-analysis.ts"] }
```

Then type `/fbn-session-analysis` in the conversation. Add `no-save` for a preview only, or an absolute directory to save there. The command waits for pi to become idle and takes pi's own session file and the current time as the cutoff. It analyses the turns completed before the command. The restricted preview appears above the editor, and the three feedback questions appear as pi menus. Each question can be skipped. Dismissing a menu defers the run and saves nothing. The command itself adds nothing to the conversation, and the model never chooses the session. It needs pi's interactive or RPC mode. Set `FBN_SESSION_ANALYSIS_LAUNCHER` to an extracted bundle's `scripts/fbn_session_analysis.py` when the extension is used without this checkout, and `FBN_PYTHON` to choose the Python executable.

For batch analysis of saved pi sessions (`~/.pi/agent/sessions/--<project path>--/<timestamp>_<id>.jsonl`), run:

```bash
python3 -m fbn session-analysis --mode batch --source-harness pi --session-file SESSION_FILE --session-name LABEL
```

Use `--session-name` because pi filenames contain the session identifier. The reader accepts session format versions 1 to 3. It follows the current branch from the last entry back to the start; abandoned branches, thinking text, tool results, compaction and branch summaries, and extension messages are excluded. Skill instructions expanded from `/skill:name` are excluded, but the words typed after them are kept. Turns that ran FBN itself are excluded. A turn runs from a user request to the agent's closing reply. Messages sent while the agent is working, and automatic retries, stay in the same turn. In batch mode an unfinished final turn defers the run; in-session mode excludes it. The recorded provider and model come from each reply, and reasoning effort comes from pi's thinking level (`off` is recorded as `none`). Input tokens include cache reads and writes. pi includes reasoning in output tokens without a separate count, so reasoning tokens remain unknown and work usage is marked partial. pi records no permission settings.

Restricted submission saving defaults on; detailed archive saving defaults off. `--save-submission` accepts an optional file path; the bare flag uses the default. Both save choices remain independent. Use `--no-save-submission` for a memory-only preview, `--session-name LABEL` for the local filename, or `--submission-root DIRECTORY` to replace the default `data/local` root. `--session-file` can repeat; `--sessions-dir` and `--session-list` (a JSON array of selected paths) explicitly remain batch mode even for one session. For multiple inputs, automatic destinations remain dated folders with session labels and unique random suffixes. Explicit save destinations are directories with ordinal filenames. `--config` selects a complete validated project configuration, never credentials or inherited chat settings. Run `--help` for all options.

The explicit-file Codex compatibility helper and pi in-session helper require one source and `--mode in-session --cutoff-at ISO_TIMESTAMP --feedback-stdin`; add `--source-harness pi` for a pi session file. Codex's default local helper above resolves its own boundary instead. For an explicit-file handoff, select the source in the invoking harness and capture the cutoff before invocation; never let the child discover its own session. The process emits a restricted preview and the three existing questions once, then retains working data in memory while the harness collects answers. Send a JSON line with `will_use` (true/false/null), `happy_with_work` (positive/neutral/negative/null) and `worked_score` (1–5/null), or the JSON value `null` for explicit skip. No reply or end of input defers publication. `--feedback-json` supplies an explicit answer set for noninteractive harness handoffs.

Batch mode never interviews the user. Load a restricted submission in the existing task-summary reviewer to add feedback; downloading preserves its random identity and increments its revision. This path does not save a source sidecar or create a synthetic conversation. Automatic judgments remain separate. Existing private reviews require exact identity/revision/fingerprint matching and stale reviews remain unavailable.

Use `--operation prepare` for a configuration-only preview without model calls or outgoing packet files. `--operation validate --submission-file FILE` validates a restricted record; `--operation report` renders the same restricted JSON; `--operation feedback --submission-file FILE --feedback-json JSON` updates only feedback and saves the revised restricted file in place by default; `--save-submission OTHER_FILE` selects another file and `--no-save-submission` disables that save. Reading a submission never restores detailed evidence. A new default invocation rereads and recomputes. An explicitly saved archive can be supplied with `--resume-archive FILE`; matching completed stages reuse only when eligible work, profile, prompts, contracts and code still match. A partial archive cannot become a submission until assessment completes. Overlong inputs defer without truncation.

### DeepSeek Harness Desktop

For the current conversation, register the maintained TypeScript extension `.dsh/extensions/fbn-session-analysis.ts` in the target DSH profile. A profile plugin patch can insert the following entry; preserve existing entries and use a dedicated test profile when validating setup:

```json
[{"insert":[{"id":"fbn-session-analysis","name":"/absolute/path/to/FBN-demo/.dsh/extensions/fbn-session-analysis.ts"}]}]
```

Then invoke `/fbn-session-analysis`, optionally followed by `no-save` or an absolute output directory. The native command takes its receiving session and matching `command/run` event directly from DSH. It holds the selected work in memory, calls the shared workflow, asks one native question group and reobserves the same prefix before publication. Only explicit Skip leaves a rating unanswered; dismissal defers. Cancellation, plugin unload and shutdown clean up owned observations and runner processes. Existing OpenCode Go authentication is reused; no credential is stored in the plugin patch.

The extension supports a checkout and the canonical extracted bundle. It discovers Python code under `scripts/` in the bundle. Python 3.9+ and a host supporting TypeScript loading are required; the installed DSH runtime fixture was verified using Node.js 22.23. `FBN_PYTHON` or the plugin's `python` setting can select the executable. Installed-runtime testing uses a temporary SDK-based profile; this is separate from verifying a rendered Electron window. Update an old `.mjs` registration to the maintained `.ts` entry instead of loading both implementations.

The native extension runs Python with the trusted plugin process's operating-system access. It does not apply DSH's per-session Read Only or Workspace Write restrictions. Its output preflight and permission tests establish operating-system write access only. Use the compatibility skill below when execution must follow the receiving conversation's DSH file policy.

For a saved conversation, use **Download session log** in DSH's session menu or enter `/export` in that chat. The reader supports the version 4 ZIP produced by DSH Desktop 0.2.2-rc.2. Pass the original ZIP. FBN reads its root conversation and keeps attachment references without loading the attached files. Recorded usage can be partial. DSH's native ZIP filename contains a session ID, so FBN uses a generic default name for the resulting report.

```bash
python3 -m fbn session-analysis --source-harness dsh --session-file EXPORT_FILE
```

For the command-line workflow, set `FBN_OPENCODE_GO_API_KEY` in the process environment. To review the generated JSON or add feedback, open it in FBN's Task Summary view.

For the existing skill compatibility path, use `fbn-session-analysis-dsh` with the Desktop Standard preset. DSH discovers it from `.dsh/skills` in the FBN workspace. To make the skill available across workspaces, run the following commands from the FBN checkout. Check the installation folder shown by `inspect` before continuing.

Leave `DSH_HOME` unset for the default `~/.dsh` folder. For a custom profile or a symbolic link to a profile, set `DSH_HOME` to its absolute path in the same shell before inspecting, installing or removing the skill. The installer rejects empty or relative values and refuses to follow links below the selected root. Project installations use the selected project independently of `DSH_HOME`.

```bash
python3 scripts/install_session_skill.py inspect --harness dsh --scope user
python3 scripts/install_session_skill.py install --harness dsh --scope user
```

Select the skill or ask DSH to use `fbn-session-analysis-dsh` in the conversation you want to analyse. DSH passes that conversation's ID to Bash. The skill opens the matching local log, freezes turns that ended before the invocation and presents three feedback questions in the same chat. Answer or explicitly skip to continue. Dismissing the questions defers the run. Ask for preview only or specify an absolute output folder. In Workspace Write mode, a save outside the chat's workspace requires DSH to allow that directory. The helper checks write access before asking for feedback or running the evaluator. If it reports `output_permission_denied`, use a writable folder, authorise the requested directory through DSH, or request a preview.

The compatibility helper reads DSH's version 4 log from its local sessions directory. It uses `zstd` for compressed logs. Make `zstd` available on the Bash search path if needed. The evaluator uses `FBN_OPENCODE_GO_API_KEY` when set and otherwise checks the existing local OpenCode Go credential from OpenCode Desktop. Replace obsolete plugin registration only with the maintained native module above; do not load both an old and new FBN command implementation into the same profile.


### Antigravity App

The integration targets Google Antigravity App 2.39.0 on macOS. Python 3.9+ and Google’s signed-in Antigravity CLI (`agy`, tested v1.5.30) are required. Both independent stages pin `--model gemini-4-hydrogen-medium` for Gemini 4 Hydrogen with medium reasoning. App and batch analysis use the signed-in Google AI plan automatically. This route requires no developer API key or separate billing setup. Missing access stops evaluation without fallback. Google’s client handles credentials. Even a preview sends eligible earlier dialogue through that client. The CLI can create its own history even for previews. FBN attempts to clean up only its newly created evaluator sessions through `agy conversations clean`. In testing, the CLI retained local transcripts after cleanup.

Install and sign in to the official client using [Google’s CLI installation guide](https://antigravity.google/docs/install/?tab=cli). If `agy` is absent, Google supplies the installer below. Run `agy` to sign in before analysis. The [headless guide](https://antigravity.google/docs/cli/headless/) describes the independent command mode.

```bash
curl -fsSL https://antigravity.google/cli/install.sh | bash
```

Install the short host skill into an existing workspace by running the installer from the checkout. Replace both example paths with absolute paths.

```bash
python3 /absolute/path/to/FBN-demo/fbn/session_analysis/skill/scripts/install_antigravity.py \
  --workspace /absolute/path/to/workspace
```

For all workspaces, use `--global` instead. The destinations are `.agents/skills/fbn-session-analysis-antigravity/` in the chosen workspace and `~/.gemini/config/skills/fbn-session-analysis-antigravity/` globally. Existing skill directories and symlinks are preserved, and an existing installation produces `skill_already_exists`. The installer adds no hook or MCP registration. To use an extracted portable bundle, run its `scripts/install_antigravity.py` with the same options. Keep that bundle in its final location because installed launch commands use absolute paths.

In the original parent conversation, invoke `/fbn-session-analysis-antigravity`. The skill first inspects the host-provided current conversation and checks output permissions. It asks the three shared feedback questions in one native questionnaire. App 2.39.0 displays these as pages within the same form. Choose one option on each page, then submit. For an unanswered question, choose its **Skip radio option**. The form's separate navigation Skip and Other actions do not supply an FBN rating. Missing answers, dismissal or cancellation leave the run without a saved report. Automatic assessment is withheld until feedback is submitted.

Append `--no-save-submission` to preview without saving or uploading. Use `--output-directory /absolute/path/to/reports` to choose a destination. The helper must receive the same output options during inspect and run. A normal run saves the validated restricted report under the default Shanghai-dated folder with an `antigravity` filename and random suffix. Human feedback can later be revised in Task Summary. A saved file also loads into Task Analytics and the dashboard without another evaluation. Post-save upload questions use the existing workflow described below. A dismissed upload question sends nothing and an upload failure preserves the local report.

For explicitly selected completed App transcripts, batch mode provides the same evaluator, restricted format, private archive option and feedback revision commands as other sources. Batch does not ask questions. Use only the selected `transcript.jsonl`, rather than another App artifact or an encrypted conversation file.

```bash
python3 -m fbn session-analysis --source-harness antigravity --mode batch \
  --session-file /absolute/path/to/transcript.jsonl --operation prepare
python3 -m fbn session-analysis --source-harness antigravity --mode batch \
  --session-file /absolute/path/to/transcript.jsonl --no-save-submission
```

Omit `--no-save-submission` to save, or add `--upload` to a saved batch run for an explicit upload. `--session-list` accepts a JSON array of selected file paths. Directory selection is limited to `transcript.jsonl`. File-based batch input cannot establish a live conversation binding. Missing work models, token measurements and timing remain unknown instead of being inferred from the current App configuration.

App and batch analysis find `agy` on `PATH` or at `~/.local/bin/agy`. Set `FBN_AGY_EXECUTABLE` to an absolute executable path to override discovery. If terminal restrictions block evaluator access, the App may request one-time permission for the exact evaluation command. Check the command before approving. Denial stops the run and leaves no report. Permanent permission changes are unnecessary.

If context verification fails, run the skill in the original parent chat without delegation or manually supplied identity variables. If `feedback_required` is returned, start a fresh invocation and submit all three native choices. If a checkpoint expires, a source changes, or the run is duplicated, start a fresh invocation. An output permission failure requires a writable destination or preview. An evaluator failure requires restoring model access before retrying. No failure permits selecting a different conversation automatically. Exact host metadata and form compatibility are required, so updated App releases need verification against [the dated evidence](history/2026-12-12-antigravity-verification.md).

To remove the integration, remove only the installed `fbn-session-analysis-antigravity` skill directory created by this installer. No hook or server configuration needs removal. Existing reports remain available. Reinstall after moving the checkout or extracted bundle, using a new destination or first removing the old installer-created alias. Refresh an older installation if its upload command lacks `--fingerprint`. The current helper refuses a decision without the original fingerprint. This protects a pending choice from applying to a different report.

## Uploading saved submissions

Uploading is optional and off until set up. It sends only saved `fbn-session-submission-1` records that pass local validation; previews, private archives, legacy records and review sidecars are never sent. The service checks the record again and stores it against the Google account that owns the key.

Connect your account in the browser:

```bash
python3 -m fbn login [--mode ask|auto|never]
```

It opens the FBN site, where you sign in with Google and approve this computer. The site then answers to a loopback port that the command opened, and the command exchanges that answer for an API key and stores it. The key is never shown. The page's answer works once, within two minutes, and only for the command that asked. The command waits up to five minutes (`--timeout SECONDS`). It keeps a key that already works unless you add `--new`; an earlier key stays valid until you revoke it on the site. `--no-browser` prints the address instead of opening it. In a terminal it prints sentences and asks for a mode if none is chosen; otherwise, or with `--json`, it prints JSON lines, `waiting` with the address and then the result, so an agent can run it when you ask.

Over SSH, or on a computer without a browser, the site can't answer to the command, which reports `browser_unavailable`. Create a key on the site instead and add it in your own terminal, never in an agent chat. This command reads the key with hidden input, checks it with the service before storing it and then asks for a mode:

```bash
python3 -m fbn upload setup [--mode ask|auto|never]
python3 -m fbn upload mode ask|auto|never
python3 -m fbn upload status
```

Keys are created by signing in with Google at `https://benchmark.flock.io`, which is also the built-in service address. `setup --base-url ADDRESS` stores another address, for example a local test copy, and giving the default address again removes that override. `FBN_BASE_URL` overrides both for one shell without being saved. An address must use `https://`; plain `http://` is accepted only for a loopback address used in local testing.

Settings live in `~/.config/fbn/` (or `FBN_CONFIG_DIR`): `upload.json` holds the mode and any address override, `credentials.json` holds the key with owner-only permissions and `uploads.json` is the upload ledger. The empty `upload.lock` file coordinates simultaneous preference changes. If you see `upload_settings_busy`, check the current mode before making a new choice. `FBN_API_KEY` overrides the stored key without being saved. `setup` refuses to run without a terminal and reports `terminal_required`; `status` never prints the key or any part of it.

An upload question applies only to the report and setting shown at the time. A changed report returns `submission_changed`. An obsolete setup or sharing question returns `upload_mode_changed`. Both stop without sending or changing settings. Review the report and current setting again.

When the helper offers recovery after login, a missing receipt or a history error, retry only with explicit approval. Use the original `upload.file` and `upload.fingerprint` below. If either is missing or has changed, stop for fresh review. A retry is unavailable while the mode is unset or `never`. A file and fingerprint can still identify a failed standalone or batch send. Only the `retry` field offers recovery after a missing receipt or history error. The separate `send` command starts a new request for the files as they are now.

After a saved current-conversation run, the mode decides the next step. `ask` presents one choice (upload or don't). `auto` sends at once. `never` does nothing. If no mode has been chosen, the run asks for one first. Each host asks in its own form: Codex's choice prompt or MCP form, the OpenCode session form, the DSH question form, the Antigravity questionnaire, the pi menu and Claude Code's question tool. Dismissing the question sends nothing and the result reports `no_answer`. If the key is missing or the service rejects it, in `auto` mode too, Claude Code asks whether to connect in the browser, then sends the saved report. Claude chat and Cowork report `unsupported_surface`. The upload step runs after the submission is saved, so an upload failure never removes or changes the saved file.

Batch runs never ask. They upload only when `--upload` is given, which requires saving; `--upload` with `--mode in-session` or `--no-save-submission` fails with `upload_requires_saved_batch_submission`. A rejected key, missing setup or rate limit stops uploads for the remaining sources, which report `not_attempted`.

```bash
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --upload
python3 -m fbn upload pending [--root FOLDER]   # saved submissions whose latest revision is not confirmed
python3 -m fbn upload retry "FILE" --fingerprint FINGERPRINT
python3 -m fbn upload send FILE...              # explicitly send the current saved files
python3 -m fbn upload remove-key
```

Sending a revision again is safe: the service answers `duplicate` and the ledger records it as confirmed. Adding feedback with `--operation feedback` creates a new revision. In `auto` mode it is sent only if an earlier revision of the record was confirmed; otherwise the result reports `revision_not_uploaded` and `upload send` sends it. The service rejects a revision older than the one it holds (`stale_revision`) and a different record under an existing revision (`revision_conflict`). Network failures, server errors and rate limits are retried a bounded number of times. Apart from `login` and `setup`, every command prints one JSON line with a `status` field, an optional `hint` and, for uploads, the service receipt identifier.

If you switch to `never` while an in-session upload is waiting to try again, the client stops before the next request. A request already sent may still reach the service. Without a receipt its outcome remains unconfirmed.

The host must obtain your approval before calling `retry`. The command checks the current mode and uses the fingerprint to verify the report. It cannot independently verify that you answered a prompt.

The web reviewer and the hosted demonstration never upload. The service has no deletion path yet. Its interface is documented in the fbn-ui repository (`docs/upload-api.md`).


## Start the application

Run commands from the repository root:

```bash
python3 run.py
```

Default address: `http://127.0.0.1:8775`. The four navigation items are shared workflow help, task summary, task analytics and dashboard. Use `--port 8786` for another port. Ctrl+C stops the service. Restart an existing service after updating code.

By default, capture imports seven days and refreshes every 60 seconds. `--interval 0` disables periodic refresh after the initial import. `--codex-home` and `--helper` select source locations; the default helper is the installed CodexBar application. An unavailable source retains last-good captured data.

`--local-dir` selects a separate private workspace for capture, the summary library and analytics together. Avoid reusing a personal workspace for tests.

## 01 Task summary

Open `/batch-review/index.html?mode=actual&source=personal`. The page opens `task-summary-2026-11-05` when present unless another default is saved in Settings. Enter a folder path and click **Load folder** to review supported summaries in that folder and all its subfolders. The list shows paths relative to the chosen folder, so files with the same name are easy to tell apart. Symbolic links within the folder are skipped. You can also open one summary file. Restricted submissions show the saved summary information and automatic classification. A conversation is shown when the record contains one.

Save optional answers about reuse, satisfaction and whether the result worked. Unanswered fields stay unknown. In a local folder, restricted submissions save the three answers inside the selected summary file. For a browser-selected restricted file, download the revised summary to keep the answers. Legacy folder reviews are saved in a `batch-review-result.json` beside the summaries they cover. Opening a parent folder also loads these reviews from its subfolders. Legacy single-file reviews and explicitly available inputs persist in `data/local/task-summary-library/`. Matching uses summary identity, revision and exact source hash.

Mark eligible sessions **available for analytics**, individually or in bulk. The selection covers available sessions across folders. Task-only and unfinished records remain reviewable but do not enter the current session pipeline. Removing/resetting library content affects managed copies; it does not remove original source folders. Previously generated reports have their own lifecycle.

To create new summaries, invoke [the skill](../fbn/session_analysis/skill/SKILL.md) in the relevant conversation, or inspect its command help:

```bash
python3 -m fbn task-summary --help
python3 -m fbn batch-summary --help
```

Try a fictional whole-session batch:

```bash
python3 -m fbn batch-summary \
  --input fbn/session_analysis/skill/examples/threads.csv \
  --sessions-dir fbn/session_analysis/skill/examples/batch-sessions \
  --output-dir data/local/batch-summary-example
```

An unchanged rerun skips existing records. Personal input can be a private CSV/JSON list of conversation links; omit `--sessions-dir` to resolve locally saved/archived records. Links do not download cloud conversations. Detailed summaries may contain private conversation/tool content; keep their output private.

For a separate folder-review server:

```bash
python3 scripts/review_batch.py /path/to/private/summaries --port 8786
```

This serves the shared reviewer and saves folder reviews; use the complete application for the persistent library and analytics.

## 02 Task analytics

Open `/?mode=actual&source=personal` to inspect the analysis embedded in summaries under the default folder saved in Task Summary settings. It includes subfolders and falls back to `data/local/task-summary-2026-11-05` when no default is saved. The batch overview compares session counts, primary categories, difficulty and reasoning levels by work model. A session counts once per model it used, so model totals can overlap. Choose a session to see its saved classification, outcomes, interaction signals, processing coverage and human feedback. Reload the page to read changes saved by the summary reviewer.

Use the standalone analytics commands for older detailed summaries and reports:

```bash
python3 -m fbn analytics --help
python3 -m fbn analytics prepare \
  --input-dir data/local/batch-summary-example \
  --output-dir data/local/session-analytics/example
python3 -m fbn analytics validate \
  --output-dir data/local/session-analytics/example
python3 -m fbn analytics report \
  --output-dir data/local/session-analytics/example
```

`validate` and `report` require a completed or partially completed saved run with assessments. These commands make no model calls. Use `run --help` for automated execution settings. Report regeneration can refresh matching human reviews without rerunning assessments.

## 03 Dashboard

Open `/observatory/index.html?source=personal`. When the local workspace contains `task-summary-2026-11-05`, the dashboard opens that batch by default. Use **Session window** in Aggregate experience to view the full batch or the last 7, 14, or 30 days. The dashboard uses the work date in each summary file and counts calendar days through today in Shanghai. Usage and feedback both cover those same sessions. Summaries without a work date appear in the full batch. The comparison view shows reuse, satisfaction and worked scores by model and reasoning setting. Open Task Analytics or Task Summary to see feedback for an individual session. Reload the dashboard to pick up saved changes.

Choose saved analytics in the evidence source menu to inspect the older selection and its rolling activity windows. The adjustable aggregate combines each configuration's number of sessions, relative to the largest, with the human worked score when both inputs are available. The number of work turns doesn't count, because needing more turns for the same work isn't better. It describes one participant's experience.

In the older saved analytics view, human feedback and task classifications cover all analyzed sessions, while activity uses the displayed rolling window. Sessions using multiple configurations can appear in several rows. The task type × complexity comparison shows matching session counts and mean worked-as-intended review scores for each type and complexity combination. Missing classifications remain unknown. Missing scores remain unavailable.

Choose the illustrative example to explore fictional data. Missing personal results stay unavailable instead of falling back to examples.

## Portable use and recovery

Build with `python3 scripts/build_skill.py`, then extract `output/build/fbn-session-analysis.zip`. Inside the extracted `fbn-session-analysis/`, use its `SKILL.md` and `scripts/` helpers with an explicit private output directory. The bundle needs Python 3.9+ and does not need this checkout, the application server or CodexBar.

Saved-snapshot re-extraction remains available:

```bash
python3 scripts/reextract_sessions.py \
  --input-dir data/local/my-batch \
  --output-dir data/local/my-batch-reextracted
```

Use separate directories. This preserves original inputs and usage while updating the retained message interpretation. It cannot recover missing original messages or source metadata.
