# Codex FBN tool integration

## Glossary

- FBN: FLock Benchmark Network. MCP: Model Context Protocol, the local tool interface.
- Codex / Pi: the target conversation application / the reference harness whose implementation remains unchanged. Session / turn: one conversation / one recorded cycle of agent work.
- Hook: executable host integration run before a tool invocation. Runtime binding: the host's receiving session, turn and tool-call identity, not model-supplied source selection.
- Elicitation: a structured question form presented by the MCP client. CLI: command-line interface.
- TypeScript: the language of the executable extension. Node.js: the runtime that executes it with type stripping, removing type annotations without a separate build. Python backend: the existing shared workflow and trusted-context tool implementation.

This directory documents the optional native tool integration. The default Codex skill runs its local Python helper directly, without server or hook registration. Follow the local skill instructions in the checkout's root `README.md`, or the root `SKILL.md` when using an extracted portable bundle.

The optional tool entry point is `.codex/extensions/fbn-session-analysis.ts`, consistently with `.pi/extensions/fbn-session-analysis.ts`. Register that TypeScript entry as the local MCP server named `fbn`. It starts the existing Python backend `fbn.session_analysis.codex_adapter` and forwards private process streams unchanged, including host metadata, tool calls and native feedback. Source selection and analysis remain in the existing canonical workflow.

Register `hooks.json` from this directory as the `PreToolUse` hook configuration. Its bytes are unchanged by the entry-point migration. Honour the target client's normal trust result for that exact definition; do not request repeated review when it is already trusted. Neither registration grants additional filesystem access.

This FBN-only normal-registration fragment uses an explicit 30-minute tool deadline; merge only these entries if normal-profile registration is separately authorised, preserving unrelated settings:

```toml
[mcp_servers.fbn]
command = "node"
args = ["--experimental-strip-types", "/absolute/path/to/FBN-demo/.codex/extensions/fbn-session-analysis.ts"]
cwd = "/absolute/path/to/FBN-demo"
startup_timeout_sec = 30
tool_timeout_sec = 1800
```

Use Node.js 22.23 or newer with type stripping and Python 3.9 or newer. `FBN_PYTHON` selects the Python executable when needed. The entry discovers the checkout runtime or an extracted bundle's `scripts/fbn` package. For a bundle, replace both absolute paths with its root and its `.codex/extensions/fbn-session-analysis.ts`. The review and smoke helpers choose the checkout or extracted root automatically and apply the same TypeScript registration only to their dedicated process.

The 1,800-second tool deadline covers two analysis stages, up to two attempts per stage at 240 seconds each (960 seconds), a separate 600-second feedback allowance, and time for source checks, runtime verification and cleanup. It does not rely on a host pausing its tool timer while a form is pending. The evaluator and feedback limits remain unchanged; no permission or security mode is altered.

The hook calls `bind_current_session` on the same connection as `summarize_current_session`. Hook requests carry host thread identity without a model call identifier. Normal calls carry independently injected thread, turn and call identifiers. The server rejects model attempts to populate bindings, consumes only the exact matching short-lived binding, validates the native transcript header and excludes the entire FBN invocation turn. Missing runtime metadata or hook trust fails with a public context error; it never falls back to the newest session.

The model-facing summary tool accepts only `no_save` or an absolute `output_directory`. It invokes the canonical workflow with Codex's existing evaluator profile and asks one native form containing the three standard feedback questions. Explicit Skip is supported per question; dismissal, missing answers and cancellation leave publication unfinished. Pi's command and launcher exchange are untouched.

This resource is registration source, not an installer. Use a dedicated temporary client/profile for controlled tests. Do not use a hook-trust bypass, overwrite user settings or disrupt an active app to register it. The target client must expose the trusted metadata and MCP form capabilities documented above; controlled live verification is recorded separately from fixture tests.

## Controlled verification and normal hook review

From the checkout, `python3 integrations/codex/probe_metadata.py` creates a dedicated stdio client and one fictional model/tool turn, reporting only injected metadata field names, types and consistency checks. It neither reads a private conversation nor invokes the evaluator. `python3 integrations/codex/smoke.py` creates two fictional conversations, invokes the actual adapter concurrently and supplies distinct declared fictional answers through the client's supported form callback. Only the latter can establish the complete workflow after hook trust is available.

The full smoke gate saves one restricted report and obtains one no-save preview. Original work uses low versus medium reasoning to distinguish the sources while both evaluators remain pinned to `gpt-6-luna` with medium reasoning. The gate checks host-returned thread/turn ownership, all completed workflow stages, the validated report schema and evaluator profile, exactly two evaluator requests per run, measured evaluator usage separated from the original native work usage, one retained original work turn, distinct thread-owned feedback, source-marker/identity exclusion, and equality between the saved file and tool result. Two displayed forms alone cannot pass this gate. Fixture tests of those assertions are separate from actual native verification.

The Python backend's recorded verification used installed Codex `0.171.0-alpha.13.2`, which injected the required normal-tool metadata. Initial controlled calls stopped before evaluation while the hook was untrusted. After the user's normal exact-definition review, a fresh dedicated client reported the maintained hook as trusted. The strengthened actual native smoke passed both concurrent full workflows, including the pinned evaluator, separate original/evaluator usage, source/feedback ownership, one validated restricted save and one no-save preview. This is backend evidence from before the TypeScript entry migration; entry transport checks and native fixture verification establish the new launch path separately. No hook-trust bypass or direct trust-store edit was used. GUI rendering was not exercised.

The TypeScript entry subsequently passed a real backend catalog/stream check and the actual Codex five-case native lifecycle matrix: explicit Skip with a validated save, dismissal, cancellation, output permission denial and dedicated host shutdown. These cases replace only FBN model drafting with declared fixture responses; outer fictional work/tool turns still use existing Codex authentication. No real FBN semantic evaluator request was repeated. The successful matrix confirmed conversation archival, client closure, owned fixture-process shutdown and removal of its exact generated reports. The test checks resolved output directories so equivalent filesystem aliases identify the same requested destination.

The controlled `probe_metadata.py --forms` check independently passed two simultaneous fictional model/tool conversations: both native grouped forms returned typed test answers and the host associated the forms with two distinct originating threads. This isolates native metadata/form transport; the subsequent full smoke verifies the trusted-hook-to-evaluator path.

`probe_metadata.py --source` independently checks the reader against a new fictional conversation's actual host-returned transcript and turn identifier. On the installed runtime it retained exactly the prior work turn and its two dialogue messages, excluding the later probe turn. This verifies native record/boundary compatibility without pretending that a host-client source probe supplies production hook trust. Each helper requests archival only of its own created test threads and closes its dedicated client. The strict smoke's first successful version did not log archival response success; normal host-managed fictional transcripts may remain.

For first-time setup where the exact hook is not yet trusted, run:

```bash
python3 integrations/codex/review_hooks.py
```

In that dedicated client, enter `/hooks`, inspect the FBN `PreToolUse` hook calling `bind_current_session`, and use the normal review interface. The installed runtime reported its exact-definition hash as `sha256:a0e6399dd470c4030b6fee065e9cdfa45f502ec8a55a75a5b07dfcc78aa1a80a` for the maintained definition. Verify the displayed definition; do not approve unrelated hooks. Exit the dedicated client afterward. The helper and smoke test use the same registration-overrides function, so the hook definition is identical. The helper runs in a disposable working directory with invocation-only FBN tool/hook overrides; it does not edit personal configuration or trust the hook automatically. Rerun the smoke test after the required review to verify trust carries over; do not pass a hook-trust bypass flag.
