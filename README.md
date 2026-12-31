# FBN-demo — Local Session Analysis & Benchmark Companion

**FBN-demo** (FLock Benchmark Network) is a local-first Python and browser application for capturing completed work from AI coding/agent conversations, evaluating session outcomes with a configured evaluation model, recording human review feedback, and comparing model/reasoning configurations.

## Install with your coding agent

Copy this into the coding agent where you want to use FBN (it must have access to your computer).

```text
Reuse my existing local copy of https://github.com/FLock-io/FBN-demo, or clone it into a persistent folder outside unrelated projects.
Verify the branch and commit. If I specified a checkout or revision, use that exact version.
Follow docs/ai-assisted-installation.md to check this coding app, verify its required evaluation model, and configure FBN upload and local settings.
Confirm the setup with me, then install, configure, and verify FBN for this app.
```

[Read the full installation instructions](docs/ai-assisted-installation.md)

## Glossary

<details>
<summary>Show terms used in this guide</summary>

- **AI / Harness:** Artificial intelligence / the application hosting an agent conversation.
- **API / HTTP:** Application programming interface / Hypertext Transfer Protocol, used for local browser and tool requests.
- **CLI / SDK / UI / UX:** Command-line interface / software development kit / user interface / user experience.
- **Codex / Claude:** Agent environments whose conversations FBN can analyse; Claude also provides in-conversation evaluation.
- **HTML / CSS / JavaScript:** The browser's markup, styling, and programming languages.
- **JSON / JSONL / CSV / SQLite / ZIP:** Structured text records / one JSON record per line / a text table / the local database format / a compressed archive.
- **Node.js / TypeScript:** The runtime executing JavaScript / typed JavaScript used for native host entry points.
- **Configuration:** Reported `(model, reasoning_effort)` pair used for the work.
- **DSH:** DeepSeek Harness Desktop, an agent app supporting session-log ZIP exports and native TypeScript extensions.
- **Evaluator:** The configured model/service that generates session narrative, evidence, and outcome assessments (defaults to `gpt-6-luna` medium via Codex for Codex/Pi, `deepseek-v4.1-flash` high via OpenCode Go for OpenCode/DSH, or `gemini-4-hydrogen` medium via signed-in Antigravity CLI for Antigravity; Claude self-evaluates in the `claude/` skill).
- **FBN:** FLock Benchmark Network.
- **Fixture:** Fictional data used for tests, examples, and the hosted demo.
- **Hook:** A host-triggered action (e.g., Codex `PreToolUse`) run before a tool call to bind the receiving conversation.
- **MCP:** Model Context Protocol, used by the optional Codex tool integration.
- **OpenCode Desktop / OpenCode Go:** The agent desktop app and the model service used to evaluate OpenCode and DSH sessions.
- **Antigravity CLI / agy:** Google’s command-line client, used to run independent Antigravity evaluations with the signed-in Google AI plan. Both stages pin `gemini-4-hydrogen-medium`.
- **Pi:** A coding-agent harness saving JSONL session trees, extended via `.pi/extensions/fbn-session-analysis.ts`.
- **Plugin** means this repository installed by an agent's plugin manager.
- **Portable bundle:** A self-contained ZIP archive (`output/build/*.zip`) that runs outside this checkout.
- **Private archive:** An explicitly requested local JSON file (`fbn-private-session-archive-1`) containing detailed conversation, narrative, and evidence.
- **Restricted submission:** The default saved JSON report (`fbn-session-submission-1`) containing only allowlisted labels, counts, dates, outcomes, and optional human feedback.
- **Reviewed feedback:** Explicit answers supplied by a human, always stored separately from automatic model assessments.
- **Session / Task / Work turn:** One conversation (potentially multiple tasks) / one user objective / one cycle of agent work.
- **Skill:** Reusable agent instructions (`SKILL.md`) paired with helper scripts.
- **Snapshot:** A static, fixed export of explicitly selected local data for read-only sharing.
- **Upload service / Upload mode:** The FBN service storing restricted submissions sent with your API key / your setting (`ask`, `auto` or `never`) for sending saved reports to it.
- **Antigravity App** is Google’s desktop conversation host. The **parent conversation** is the chat in which the user invokes the skill.
- **Checkpoint** means a short-lived reference that binds the earlier work, current invocation and output choice.

</details>

## Overview

- **Zero external Python dependencies:** runs on Python 3.9+ standard library and vanilla HTML/CSS/JavaScript.
- **Privacy by default:** FBN holds detailed transcripts, narratives, and evidence in memory; the Antigravity CLI may retain its own history; only an allowlisted, restricted JSON report (`fbn-session-submission-1`) is saved locally unless you explicitly opt into a private archive. Even a preview can send selected content to the evaluator. Reports go to FBN only when you enable uploads (see [Uploading Summaries](#uploading-summaries-optional)).
- **Multi-harness support:** works with **Codex**, **OpenCode Desktop**, **DeepSeek Harness Desktop (DSH)**, **Antigravity App**, **Pi**, and **Claude** (Claude chat, Cowork, and Claude Code).

```text
Agent conversations (Codex / OpenCode / DSH / Antigravity / Pi / Claude) or saved exports
                              ↓
       01 Task Summary   — capture, inspect, add human review feedback
                              ↓
       02 Task Analytics — browse classifications, outcomes, signals & coverage
                              ↓
       03 Dashboard      — aggregate & compare configurations (model × reasoning)
```

---

## Contents

- [Prerequisites](#prerequisites)
- [Quick Start: Analyse a Conversation](#quick-start-analyse-a-conversation)
- [Quick Start: Local Web App](#quick-start-local-web-app)
- [Install & Use in Your Agent Harness](#install--use-in-your-agent-harness)
  - [Harness Overview](#harness-overview)
  - [Codex (Default Local Skill & Optional MCP Tool)](#codex)
  - [OpenCode Desktop](#opencode-desktop)
  - [DeepSeek Harness Desktop (DSH)](#deepseek-harness-desktop-dsh)
  - [Google Antigravity App](#google-antigravity-app)
  - [Pi](#pi)
  - [Claude (Chat, Cowork, and Claude Code)](#claude-chat-cowork-and-claude-code)
- [Command-Line Usage (Batch & Maintenance)](#command-line-usage-batch--maintenance)
- [What Gets Captured, Analysed & Saved](#what-gets-captured-analysed--saved)
- [Uploading Summaries (Optional)](#uploading-summaries-optional)
- [Environment Variables](#environment-variables)
- [Portable Bundles, Verification & Hosted Demo](#portable-bundles-verification--hosted-demo)
- [Repository Layout & Further Documentation](#repository-layout--further-documentation)

---

## Prerequisites

| Requirement | Needed For | Notes |
|---|---|---|
| **Python 3.9+** | Everything (web app, CLI, all skills) | Standard library only — no `pip install` needed. |
| **Node.js 22.23+** | Optional TypeScript host entry points (`.codex`, `.dsh`, `.pi`) and dev test suite | Uses built-in `--experimental-strip-types` (no build step). |
| **Evaluation model access** | Session summary and analysis, except in Claude | In Claude chat, Cowork and live Claude Code sessions, Claude assesses the work itself. Other sources require the configured evaluator. Codex and Pi use signed-in Codex CLI with `gpt-6-luna` at medium reasoning. OpenCode and DSH use OpenCode Go with `deepseek-v4.1-flash` at high reasoning. Antigravity uses signed-in Antigravity CLI with `gemini-4-hydrogen-medium` through the Google AI plan. Saved Claude Code logs analysed through the batch workflow use the Codex profile. |
| **`zstd` CLI** *(optional)* | DSH compatibility skill reading compressed local logs | Only needed if using `.dsh/skills/fbn-session-analysis-dsh`. |
| **CodexBar** *(optional)* | Local companion usage capture on macOS | Optional; the app works without it. |

> **Note on evaluators:** Evaluator profiles are pinned in [`fbn/session_analysis/config.py`](fbn/session_analysis/config.py) and [`fbn/session_analysis/skill/models.json`](fbn/session_analysis/skill/models.json) with silent fallback disabled — unsupported profiles, missing credentials, or an inaccessible model stop with an explicit error instead of silently switching models.

---

## Quick Start: Analyse a Conversation

Claude Code, Codex and pi install FBN as a plugin. You need Python 3.9 or later, but no checkout.

| Agent | 1. Install | 2. Start, in the conversation to analyse |
|---|---|---|
| **Claude Code** | `/plugin install fbn --marketplace FLock-io/FBN-demo` | *"Use FBN to analyse this conversation"* or `/fbn:session-analysis` |
| **Codex** | `codex plugin marketplace add FLock-io/FBN-demo`<br>`codex plugin add fbn@flock` | `$fbn:fbn-session-analysis` |
| **pi** | `pi install git:github.com/FLock-io/FBN-demo` | `/fbn-session-analysis` |

FBN asks three questions about the work and saves a report on your computer. To share reports with the benchmark, choose to upload when FBN asks; it then opens your browser once so that you can sign in and approve ([details](#uploading-summaries-optional)). Updating, other agents and installing from a checkout are covered [below](#install--use-in-your-agent-harness).

---

## Quick Start: Local Web App

From the repository root, start the loopback server (binds to `127.0.0.1` only):

```bash
python3 run.py
```

Then open any of the four views in your browser:

| View | Local URL | Purpose |
|---|---|---|
| **00 Workflow Help** | http://127.0.0.1:8775/workflow.html | Overview and navigation guide |
| **01 Task Summary** | http://127.0.0.1:8775/batch-review/index.html?mode=actual&source=personal | Open a folder or file, inspect summaries, and save human review feedback |
| **02 Task Analytics** | http://127.0.0.1:8775/?mode=actual&source=personal | Inspect saved session classifications, outcomes, signals, and coverage |
| **03 Dashboard** | http://127.0.0.1:8775/observatory/index.html?source=personal | Compare usage and human feedback across `(model, reasoning_effort)` setups |

### Common Server Options

`python3 run.py` and `python3 -m fbn serve` start the same application. Useful flags (`--help` lists all options):

```bash
python3 run.py --port 8786                          # Use a different local port
python3 run.py --local-dir /path/to/workspace       # Isolated private data directory
python3 run.py --interval 0                         # Disable 60s periodic capture refresh
python3 run.py --days 30                            # Import 30 days of local Codex logs (default: 7)
```

**Default folder behavior:** Task Summary, Task Analytics, and Dashboard read restricted submissions from the default folder saved in Task Summary **Settings** (including subfolders). When no default folder is saved yet, they look for `data/local/task-summary-2026-11-05` if present. Restart the server after updating source files.

---

## Install & Use in Your Agent Harness

In-conversation skills and native extensions run **independently** of the browser server (`python3 run.py`). This repository never modifies your personal application profiles automatically. For Claude Code, Codex and pi, the [plugin](#quick-start-analyse-a-conversation) is the simplest route; use it or a linked skill, not both. To use a checkout, or another agent, follow the snippet for your harness below, replacing `/absolute/path/to/FBN-demo` with the absolute path to this checkout.

### Harness Overview

| Harness | Recommended Route | How to Invoke | Default Evaluator | Feedback UX |
|---|---|---|---|---|
| **Codex** | Plugin or local skill *(no server/hook needed)* | `$fbn:fbn-session-analysis` for the plugin, `$fbn-session-analysis` for the linked skill | Codex (`gpt-6-luna`, medium) | Built-in choice prompt (`request_user_input_async`) |
| **Codex** *(optional)* | MCP server + `PreToolUse` hook | Ask assistant to call `summarize_current_session` | Codex (`gpt-6-luna`, medium) | Native MCP elicitation form |
| **OpenCode Desktop** | Local skill *(no MCP server or plugin needed)* | `@fbn-session-analysis-opencode` or point OpenCode at `SKILL.md` | OpenCode Go (`deepseek-v4.1-flash`, high) | Native OpenCode grouped form |
| **DSH** *(Desktop compat)* | Local Bash skill *(works in DSH Desktop today)* | Select `fbn-session-analysis-dsh` | OpenCode Go (`deepseek-v4.1-flash`, high) | DSH `ask_user_question` choice form |
| **DSH** *(developer / SDK)* | Native TS extension | `/fbn-session-analysis` | OpenCode Go (`deepseek-v4.1-flash`, high) | Native DSH grouped form |
| **Google Antigravity App** | Local Python skill | `/fbn-session-analysis-antigravity` | Antigravity CLI (`gemini-4-hydrogen-medium`) | One native three-page questionnaire |
| **Pi** | Plugin *(native TS extension)* | `/fbn-session-analysis` | Codex (`gpt-6-luna`, medium) | Sequential Pi menus *(shows preview above editor)* |
| **Claude Code** | Plugin | *"Use FBN to analyse this conversation"* or `/fbn:session-analysis` | Claude (self-evaluation of the session's own log) | Question tool |
| **Claude** *(Chat / Cowork)* | Uploadable skill | *"Use FBN to analyse this conversation."* | Claude (in-context self-evaluation) | Question tool or single chat prompt |

> **How feedback works:** Every in-conversation run asks the same three optional questions about the **original work** (not the analysis run):
> 1. **Will I use this result?** — `Yes` / `No` / `Skip`
> 2. **Was I happy with the work?** — `Positive` / `Neutral` / `Negative` / `Skip`
> 3. **Did the result actually work?** — `1` (did not work) to `5` (fully worked) / `Skip`
>
> **Explicit Skip** saves the report with unanswered fields set to `null`. **Dismissing or cancelling** defers the run and saves nothing. In Antigravity, Codex, OpenCode, and DSH, automatic outcome verdicts are withheld until you submit or explicitly skip feedback.

---

### Codex

<a id="codex-use-the-local-skill"></a>
#### Option A: Local Skill *(Recommended — no MCP server or hook setup)*

1. **Install across all your projects** from the FBN checkout after confirming scope and checking for an existing plugin or shortcut:

   ```bash
   python3 scripts/install_session_skill.py inspect --harness codex --scope user
   python3 scripts/install_session_skill.py install --harness codex --scope user
   ```

   Use `--scope project --project /absolute/project` for project-only installation. A stale FBN shortcut requires separate confirmation before adding `--replace-link`; never overwrite an unrelated skill folder.

   *(For a single-project install, link into that project's `.agents/skills/fbn-session-analysis` instead. You can also ask Codex directly to read `/absolute/path/to/FBN-demo/fbn/session_analysis/skill/SKILL.md`.)*

2. **Invoke in your conversation:**
   - **CLI / IDE:** select the discovered FBN skill (some Codex versions display even the linked skill as `$fbn:fbn-session-analysis`)
   - **Desktop app:** select the discovered FBN skill and verify its actual linked checkout

3. **Save options:** Ask naturally for a preview only (`--no-save-submission`) or an explicit absolute output directory (`--output-directory /absolute/path/to/reports`).

**How it works:** Codex starts `fbn/session_analysis/skill/scripts/fbn_codex_session.py` in a persistent shell (`tty: true`), binds to Codex's runtime-provided current-chat identity (`CODEX_THREAD_ID`), freezes all turns prior to the invocation, and presents all three questions together via Codex's built-in choice-prompt tool (`request_user_input_async`). Plain-text question lists do not satisfy the skill contract unless you explicitly ask to bypass the choice prompt. Missing or ambiguous chat context stops safely — it never guesses the newest log.

#### Option B: Optional Codex MCP Tool + Hook *(Stronger tool-call binding & native MCP forms)*

Only needed if you want host-native MCP elicitation forms and independent hook verification of session/turn/tool-call IDs. Requires Node.js 22.23+.

1. **Register the MCP server** by merging into `~/.codex/config.toml` (user-wide) or `.codex/config.toml` (project-only):

   ```toml
   [mcp_servers.fbn]
   command = "node"
   args = ["--experimental-strip-types", "/absolute/path/to/FBN-demo/.codex/extensions/fbn-session-analysis.ts"]
   cwd = "/absolute/path/to/FBN-demo"
   startup_timeout_sec = 30
   tool_timeout_sec = 1800
   ```

2. **Register the `PreToolUse` binding hook:** When `FBN-demo` is your open workspace, `.codex/hooks.json` is already present. For another project, merge the hook entry from [`.codex/hooks.json`](.codex/hooks.json) into that project's `.codex/hooks.json`. *(Keep only one loaded FBN hook definition per conversation so it does not run twice.)*
3. **Reload Codex and trust the hook** through `/hooks` or the desktop hook-review UI if prompted for the first time.
4. **Invoke:** Ask Codex explicitly to call the registered `fbn` tool `summarize_current_session`. Optional tool arguments: `{"no_save": true}` or `{"output_directory": "/absolute/path/to/reports"}`.

Full registration and hook-verification details live in [`.codex/README.md`](.codex/README.md).

---

### OpenCode Desktop

Requires Python 3.9+ and an OpenCode Go credential (either already configured in OpenCode Desktop or supplied via `FBN_OPENCODE_GO_API_KEY`). **No MCP server, plugin, `opencode.json` edit, or Node.js installation is needed.**

1. **Install globally** across projects via a standard OpenCode skill symlink (or use automatically inside the `FBN-demo` checkout via `.opencode/skills/`):

   ```bash
   python3 scripts/install_session_skill.py inspect --harness opencode --scope user
   python3 scripts/install_session_skill.py install --harness opencode --scope user
   ```

   *(OpenCode Desktop also auto-discovers shared Codex/Claude skills. Use its dedicated `fbn-session-analysis-opencode` route, never modify the generic Codex link for OpenCode. To restrict installation to this project, use `--scope project --project /absolute/project`.)*

2. **Invoke in the conversation to analyse:**

   ```text
   @fbn-session-analysis-opencode
   ```

   Optionally ask for preview-only (`--no-save-submission`) or an absolute destination directory (`--output-directory /absolute/path/to/reports`). OpenCode injects `OPENCODE_SESSION_ID` into its built-in `shell` tool automatically; the local Python helper (`fbn/session_analysis/skill/scripts/fbn_opencode_session.py`) exports the current session, runs the OpenCode Go evaluator, opens one native OpenCode grouped feedback form directly in that conversation, and saves the restricted report.

---

### DeepSeek Harness Desktop (DSH)

DSH currently offers two routes depending on how you run it:

#### Option A: Desktop Compatibility Skill *(Works directly in DSH Desktop today)*

1. **Install across workspaces** (or use automatically inside the `FBN-demo` workspace):

   ```bash
   python3 scripts/install_session_skill.py inspect --harness dsh --scope user
   python3 scripts/install_session_skill.py install --harness dsh --scope user
   ```

2. **Invoke:** Select `fbn-session-analysis-dsh` or ask DSH to run it in the current conversation. Ask for preview-only or an absolute output folder as needed.
3. **Workspace Write permissions:** In DSH's **Workspace Write** mode, saving to a folder outside the chat's workspace (such as `FBN-demo/data/local/`) returns `output_permission_denied` before any model call. Choose a writable folder inside the workspace or request a preview. With automatic uploads, the local upload history must also be writable; otherwise stop before evaluation. Broaden writable roots only if you explicitly choose to do so.

#### Option B: Native TypeScript Extension *(Developer / SDK profile)*

> **Note:** This checkout provides the `.dsh/extensions/fbn-session-analysis.ts` developer extension and profile patch, not yet a packaged GUI bundle for Desktop's *Plugins → Add plugin* installer.

1. Save a profile patch file (`fbn-session-analysis.patch.json`):

   ```json
   [
     {
       "insert": [
         {
           "id": "fbn-session-analysis",
           "name": "/absolute/path/to/FBN-demo/.dsh/extensions/fbn-session-analysis.ts"
         }
       ]
     }
   ]
   ```

2. Launch a dedicated SDK profile with the patch:

   ```bash
   dsh --profile fbn-session-analysis --from-default-profile sdk --patch /absolute/path/to/fbn-session-analysis.patch.json
   ```

3. Once loaded in an interactive host profile, invoke the native slash command directly:

   ```text
   /fbn-session-analysis
   /fbn-session-analysis no-save
   /fbn-session-analysis /absolute/path/to/reports
   ```

---

### Google Antigravity App

For the macOS app, the [assisted installation guide](docs/ai-assisted-installation.md) uses the dedicated Antigravity installer. To inspect, install and verify it for one existing workspace, run these commands from the same checkout. Replace the workspace path.

```bash
python3 scripts/install_session_skill.py inspect --harness antigravity --scope project --project /absolute/path/to/project
python3 scripts/install_session_skill.py install --harness antigravity --scope project --project /absolute/path/to/project
python3 scripts/install_session_skill.py inspect --harness antigravity --scope project --project /absolute/path/to/project
```

An `installed` result verifies the generated skill and its absolute launcher paths. Keep that checkout in place. For manual installation on a fresh workspace, you can also call the dedicated installer directly.

```bash
python3 fbn/session_analysis/skill/scripts/install_antigravity.py --workspace /absolute/path/to/project
```

Install and sign in to [Google’s Antigravity CLI](https://antigravity.google/docs/install/?tab=cli) first. If `agy` is absent, Google provides `curl -fsSL https://antigravity.google/cli/install.sh | bash`. The evaluator uses its [headless mode](https://antigravity.google/docs/cli/headless/) and the Google AI plan.

Use `--global` instead of `--workspace …` to make it available across projects. In an extracted portable bundle the installer is `scripts/install_antigravity.py`. Keep the checkout or bundle in place. No server or hook registration is needed.

In the original conversation, select **/fbn-session-analysis-antigravity** from the slash menu. For a preview append `--no-save-submission`. For a different destination append `--output-directory /absolute/path/to/reports`. Both stages pin `--model gemini-4-hydrogen-medium` for Gemini 4 Hydrogen with medium reasoning through the signed-in Antigravity CLI. Earlier eligible dialogue goes through the signed-in client even for a preview. The CLI can create its own history even for previews. FBN attempts to clean up only its newly created evaluator sessions through `agy conversations clean`. In testing, the CLI retained local transcripts after cleanup. The signed-in Google AI plan supplies access through `agy`, which FBN finds on `PATH` or at `~/.local/bin/agy`. There is no model fallback. Reinstall an alias generated before this evaluator change by removing only its installer-created skill directory and running the installer again.

Select an answer on each page, using the **Skip radio option** for any rating you wish to leave unanswered, then press **Submit**. Cancellation leaves the run unsaved. A successful save returns the validated report and its location. See the [usage guide](docs/usage.md) for recovery and the [verification report](docs/history/2026-12-12-antigravity-verification.md) for tested versions and limits.

---

### Pi

Requires an authenticated Codex CLI (Pi sessions are evaluated by Codex `gpt-6-luna` so scores stay comparable with Codex sessions; Pi's own model is never used).

1. **Install:** `pi install git:github.com/FLock-io/FBN-demo` (update with `pi update --extensions`). Inside this trusted checkout, Pi auto-discovers `.pi/extensions/fbn-session-analysis.ts`. To use the checkout in all projects, add it to `~/.pi/agent/settings.json` and run `/reload` (or restart Pi):

   ```json
   {
     "extensions": ["/absolute/path/to/FBN-demo/.pi/extensions/fbn-session-analysis.ts"]
   }
   ```

2. **Invoke in an interactive or RPC Pi conversation:**

   ```text
   /fbn-session-analysis
   /fbn-session-analysis no-save
   /fbn-session-analysis /absolute/path/to/reports
   ```

---

### Claude (Chat, Cowork, and Claude Code)

The Claude skill lives under [`claude/`](claude/SKILL.md). Unlike the external-evaluator harnesses above, **Claude assesses its own conversation directly** using the shared FBN rules, and the bundled Python helper (`claude/fbn-session-analysis-chat/scripts/analyze.py`) validates the drafts and writes the same `fbn-session-submission-1` format.

- **No external API key or Codex/OpenCode runtime required** (Python 3.9+ and code execution must be available).
- **In Claude Code**, the helper reads the current session's own log, so the report has the measured model, reasoning effort, tokens and timing. Claude Code's log format can change in any release; whatever can't be read is recorded as `unknown`.
- **In Claude chat and Cowork**, Claude sees only the visible dialogue, so those fields remain `unknown`/`null`. Source coverage is marked `partial` everywhere.

#### Install & Invoke

- **Claude Chat / Cowork:** Build the uploadable ZIP bundle with `python3 claude/build_skill.py` (outputs `output/build/fbn-session-analysis-chat.zip`), upload it as a skill, then ask: *"Use FBN to analyse this conversation."*
  - Default save location: `/mnt/data/task-summary-YYYY-MM-DD/` in Claude chat; the selected working folder in Cowork.
- **Claude Code:** Run `/plugin install fbn --marketplace FLock-io/FBN-demo`. Before version 2.1.275, run `/plugin marketplace add FLock-io/FBN-demo`, then `/plugin install fbn@flock`. Without the plugin, extract the ZIP bundle into your Claude Code skills folder, or point Claude Code at [`claude/SKILL.md`](claude/SKILL.md) in this checkout.
  - Default save location: `~/.config/fbn/reports/task-summary-YYYY-MM-DD/` for the plugin, or `data/local/task-summary-YYYY-MM-DD/` inside the repository or the extracted skill folder.

---

## Command-Line Usage (Batch & Maintenance)

> **Tip:** Do not run `.codex/extensions/*.ts` directly in a terminal — that starts a stdio protocol server waiting for a host. For terminal/batch automation over saved session files, use `python3 -m fbn session-analysis`.

### Analyse Saved Session Files (Batch Mode)

```bash
# Codex JSONL rollout
python3 -m fbn session-analysis --mode batch --source-harness codex --session-file /path/to/session.jsonl

# OpenCode Desktop native V2 JSON export (requires FBN_OPENCODE_GO_API_KEY)
python3 -m fbn session-analysis --mode batch --source-harness opencode --session-file /path/to/export.json

# DSH v4 session-log ZIP export (requires FBN_OPENCODE_GO_API_KEY)
python3 -m fbn session-analysis --mode batch --source-harness dsh --session-file /path/to/export.zip

# Antigravity App native transcript (requires signed-in agy)
python3 -m fbn session-analysis --mode batch --source-harness antigravity --session-file /path/to/transcript.jsonl

# Pi JSONL session file (use --session-name because Pi filenames embed session IDs)
python3 -m fbn session-analysis --mode batch --source-harness pi --session-file /path/to/session.jsonl --session-name my-task
```

Batch mode never prompts interactively; missing human feedback stays `null` and can be added later in the **01 Task Summary** web reviewer without rerunning any model.

### Common CLI Flags

| Flag | Effect |
|---|---|
| `--sessions-dir DIR` / `--session-list FILE` | Analyse a directory of saved sessions or a JSON array of file paths (always batch mode). |
| `--no-save-submission` | Print a restricted preview without writing a file. |
| `--save-submission [FILE]` | Save restricted JSON to default dated folder (no argument) or an explicit file/directory. |
| `--submission-root DIR` | Override the default `data/local` root for automatic dated folders. |
| `--session-name LABEL` | Set a descriptive filename slug instead of deriving one from the source filename. |
| `--save-private-archive FILE` | Explicitly save an owner-only detailed archive (`fbn-private-session-archive-1`) containing conversation, narrative, and evidence. |
| `--resume-archive FILE` | Reuse validated stages from an explicitly saved archive when source, profile, prompts, and code still match. |
| `--upload` | Batch only: upload each saved restricted submission to your configured FBN upload service for this run. Requires saving; see [Uploading Summaries](#uploading-summaries-optional). |
| `--operation prepare\|validate\|report\|feedback` | Inspect resolved config without model calls (`prepare`), validate a saved submission (`validate`), render (`report`), or attach feedback (`feedback --submission-file FILE --feedback-json JSON`). |

### Legacy Maintenance Commands

Existing detailed-capture commands remain available for maintaining older private records:

| Command | Purpose |
|---|---|
| `python3 -m fbn task-summary --help` | Create a single-task detailed summary (`fbn-task-summary-1`). Reviewable, but excluded from whole-session analytics. |
| `python3 -m fbn batch-summary --help` | Create legacy detailed whole-session summaries (`fbn-session-summary-1`) with checkpoints. |
| `python3 -m fbn analytics --help` | Run legacy `prepare` / `run` / `validate` / `report` analytics over a folder of detailed summaries. |
| `python3 scripts/review_batch.py DIR --port 8786` | Start a standalone folder-only review server without the full companion. |
| `python3 scripts/reextract_sessions.py --input-dir A --output-dir B` | Reclassify saved legacy summary messages into a new directory without altering original usage. |

---

## What Gets Captured, Analysed & Saved

### Default Save Destination & Formats

- **Restricted submission (saved by default):** `data/local/task-summary-YYYY-MM-DD/<session-label>-<random-id>.json` (folder date uses `Asia/Shanghai`). Contains only allowlisted fields:
  - **Scope & timing:** execution status, work start/end calendar dates (Shanghai), elapsed minutes, first-token latency, work-turn and follow-up counts.
  - **Work setup & usage:** harness, provider, model ID, reasoning effort/variant, runtime version, permissions, setup-change segments, tool-call counts by category, and token usage (with `missing`/`partial` flags).
  - **Automatic analytics:** work category (primary/secondary), difficulty, multi-objective flag, validated outcomes (`acceptance`, `satisfaction`, `task_success` with confidence/basis/unknown reasons), follow-up intent counts, reaction counts, iteration state, and validation/coverage quality counts.
  - **Optional human feedback:** `will_use`, `happy_with_work`, and `worked_score` (kept strictly separate from automatic verdicts).
  - **Excluded:** raw messages, free-text narrative, quotes, file paths, source session IDs, hashes, and exact timestamps.
- **Private archive (opt-in only via `--save-private-archive`):** `fbn-private-session-archive-1`, containing the detailed conversation, narrative, evidence quotes, and full provenance for local inspection or stage resumption.

### Privacy & Operational Boundaries

- **Application no-save rule:** Without `--save-private-archive`, detailed dialogue and model drafts remain in process memory and diagnostics exclude private payloads. Codex is invoked with `--ephemeral`, `--ignore-user-config`, `--ignore-rules`, and `history.persistence="none"` (note: this is an application policy and does not guarantee the absence of Codex-managed runtime files or provider-side retention).
- **Honest unknowns:** Missing measurements stay `null`/`unknown` rather than becoming `0`. Insufficient evidence produces `unknown` outcomes. Reported model names and settings are recorded as reported, not independently attested by providers.
- **Local storage paths preserved:** `data/local/task-summary-library/` (legacy selection library), `data/local/session-analytics/` (legacy analytics runs), and `data/local/fbn.sqlite3` (separately captured task metadata; never merged into session-analytics totals).

---

## Uploading Summaries (Optional)

You can send saved restricted submissions to the FBN upload service, where they are linked to the Google account that owns your API key. Only records that pass `validate_submission` are sent: never conversation text, narratives, quotes, file paths, session identifiers or a private archive. Previews are never uploaded.

1. **Connect your account.** When an upload needs it, Claude Code and Codex offer to do this for you. You can also run it yourself, in a checkout:

   ```bash
   python3 -m fbn login
   ```

   Your browser opens [benchmark.flock.io](https://benchmark.flock.io), where you sign in with Google and approve this computer. FBN stores its API key owner-only in your user config folder (`~/.config/fbn/credentials.json`) and never shows it. You can revoke it on the site.

   *Over SSH or without a browser:* create a key on the site and run `python3 -m fbn upload setup` in your own terminal, which reads it with hidden input. Never paste a key into an agent chat. `FBN_API_KEY` can be used instead of a stored key. To use another service, for example a local test copy, set `FBN_BASE_URL` or pass `--base-url` to `upload setup`.

2. **Choose a mode** (change it any time with `python3 -m fbn upload mode ask|auto|never`):

| Mode | After a saved in-session run |
|---|---|
| `ask` | One question: upload this summary, or don't. |
| `auto` | The summary is uploaded right away. |
| `never` | Nothing is sent. |
| *(not chosen yet)* | The next in-session run asks which mode to use. |

Every harness asks in its own native choice form (Codex choice prompt or MCP form, OpenCode form, DSH question form, Antigravity questionnaire, Pi menu, Claude Code question tool). Dismissing a question sends nothing. Claude chat and Cowork never upload. Batch runs never ask and upload only with `--upload`.

Other commands:

```bash
python3 -m fbn upload status            # mode, service host and key source (never the key)
python3 -m fbn upload retry "FILE" --fingerprint FINGERPRINT  # reuse the original approved report
python3 -m fbn upload send FILE...      # new request for the current saved files
python3 -m fbn upload pending           # saved submissions whose latest revision isn't uploaded
python3 -m fbn upload remove-key        # delete the stored key
```

When a retry is offered, use the original file and upload fingerprint (the value identifying the exact report you reviewed). If either changed or your upload setting no longer allows a retry, stop and review again. When the service has already received that revision, it answers `duplicate`. When you add feedback later (`--operation feedback`), a new revision of an uploaded record is sent automatically in `auto` mode; otherwise send it with `upload send`. The web reviewer does not upload. The service has no deletion path yet. The service's API is documented in the fbn-ui repository (`docs/upload-api.md`).

---

## Environment Variables

| Variable | Used By | Purpose |
|---|---|---|
| `FBN_OPENCODE_GO_API_KEY` | OpenCode & DSH evaluators | API key for OpenCode Go (`deepseek-v4.1-flash`). Optional in OpenCode/DSH desktop flows if OpenCode Desktop already stores a key. |
| `FBN_AGY_EXECUTABLE` | Antigravity evaluator | Optional absolute path to Google’s signed-in `agy` executable. Defaults to `PATH` or `~/.local/bin/agy`. |
| `FBN_CODEX_EXECUTABLE` | Codex & Pi evaluators | Explicit path to the `codex` binary (otherwise checks bundled macOS app paths and `PATH`). |
| `FBN_PYTHON` | `.codex`, `.dsh`, `.pi` TS entries | Explicit Python 3.9+ executable path when the host does not inherit your shell `PATH`. |
| `FBN_API_KEY` | Uploads | FBN upload API key, used instead of the stored one and never stored. |
| `FBN_BASE_URL` | Uploads, tests | Another FBN upload service address (`https://…`), used instead of the built-in `https://benchmark.flock.io` or a `--base-url` override. Tests point it at a closed loopback port. |
| `FBN_CONFIG_DIR` | Uploads, tests | Folder for upload settings, key and ledger (default `~/.config/fbn`). Tests point it at a temporary folder with uploads off. |
| `FBN_SESSION_ANALYSIS_LAUNCHER` | `.pi/extensions/fbn-session-analysis.ts` | Path to an extracted portable bundle's `scripts/fbn_session_analysis.py` when using Pi outside this checkout. |

---

## Portable Bundles, Verification & Hosted Demo

### Build Portable Skill Archives

Both bundles write to ignored `output/build/` and run outside this repository checkout:

```bash
python3 scripts/build_skill.py         # → output/build/fbn-session-analysis.zip (Codex, OpenCode, DSH, Antigravity, Pi)
python3 claude/build_skill.py          # → output/build/fbn-session-analysis-chat.zip (Claude chat / Cowork / Code)
```

### Run Verification Checks

```bash
python3 scripts/check.py
```

Runs all Python unit/integration tests, Node.js browser & TypeScript tests, temporary portable & Claude bundle checks, maintained-source privacy scanning, and JS/TS syntax checks. *(Local HTTP server tests need permission to bind temporary loopback ports. No model calls, uploads or deployments are performed: checks use a temporary upload settings folder with uploads off, and upload tests use a fictional loopback service.)*

### Fictional Hosted Demo & Read-Only Snapshots

- **Hosted demo (https://fbn-demo.vercel.app):** Serves fictional dashboard fixtures only (`api/demo.py` + `scripts/build_hosted.py`). Browser-selected summary files stay in page memory and reviewed JSON can be downloaded; the hosted service cannot read local folders, persist a library, or run analytics.
- **Protected read-only snapshots:** You can export and stage a static, explicitly selected batch of local restricted submissions for Vercel preview behind verified deployment protection using `scripts/export_snapshot.py --restricted-submissions` and `scripts/stage_snapshot.py`. See [`docs/development.md`](docs/development.md#protected-read-only-snapshot) for the full audit and staging workflow.

---

## Repository Layout & Further Documentation

```text
FBN-demo/
├── fbn/
│   ├── session_analysis/  # Canonical engine, capture/, analysis/, transports/, summary/, skill/, adapters & local services
│   ├── dashboard/         # Restricted-submission reader, comparisons & captured-task SQLite engine
│   ├── app/               # Loopback HTTP server and allowlisted browser asset routes
│   └── shared/            # Shared captured-task feedback validation
├── web/                   # Browser UI: task-summary/, task-analytics/, dashboard/, shared/
├── .codex/                # Optional Codex MCP TS entry point, hooks.json & registration README
├── .opencode/             # OpenCode Desktop local skill (no MCP server required)
├── .dsh/                  # DSH native TS entry point & compatibility skill
├── .pi/                   # Pi native TS extension
├── .claude-plugin/, .codex-plugin/, .agents/plugins/, package.json   # Plugin manifests: Claude Code, Codex, Pi
├── claude/                # Self-evaluating Claude chat / Cowork / Claude Code skill & builder
├── integrations/antigravity/ # Antigravity skill template for the installer
├── integrations/codex/    # Controlled Codex smoke, metadata probe & hook-review helpers
├── scripts/               # Verification (check.py), bundle/hosted/snapshot builders & harness TS launcher
├── api/                   # Thin serverless entry point for fictional hosted demo
├── data/fixtures/         # Fictional example inputs (data/local/ is git-ignored private data)
├── tests/                 # Python and Node.js component & integration test suites
├── docs/                  # AI-assisted install, usage, architecture, development, examples & history
└── run.py, README.md, AGENTS.md
```

### Detailed Guides

- **[AI-Assisted Installation (`docs/ai-assisted-installation.md`)](docs/ai-assisted-installation.md)** — Agent-guided setup, evaluator verification, FBN upload/local configuration, and per-harness checks for the coding app you are using.
- **[Usage Guide (`docs/usage.md`)](docs/usage.md)** — Complete operational details for all harnesses, feedback contracts, CLI options, and web views.
- **[Architecture Guide (`docs/architecture.md`)](docs/architecture.md)** — Component ownership, data/record schemas, storage boundaries, and browser route mapping.
- **[Development Guide (`docs/development.md`)](docs/development.md)** — Test gates, controlled native smoke checks, portable builds, hosted demo, and snapshot staging.
- **[Codex MCP Registration (`.codex/README.md`)](.codex/README.md)** — Optional Codex MCP server, `PreToolUse` hook trust review, and smoke-test instructions.
- **[Historical Reference (`docs/history/README.md`)](docs/history/README.md)** — Dated designs, verification checkpoints, and archived evidence.
