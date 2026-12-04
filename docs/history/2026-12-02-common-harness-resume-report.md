# Common harness implementation — immediate pause and resume report

## Glossary

- FBN: FLock Benchmark Network. Harness: the application hosting a conversation. DSH: DeepSeek Harness Desktop.
- Pi: the reference harness whose existing implementation is protected. Codex and OpenCode are the other target conversation applications.
- Host adapter: executable code owning source selection, feedback and cancellation inside a harness. Controller: the shared owner of one invocation; it calls the existing analysis workflow.
- Evaluator: the separately configured model assessing captured work. Fixture evaluator: declared fictional model responses used to test integration without real FBN model requests.
- Native runtime: the installed application's actual command/tool/question services; graphical window rendering is a separate check.
- Control turn: FBN's own invocation or feedback activity, excluded from original work. MCP: Model Context Protocol, the local tool/form interface.
- CLI: command-line interface. SHA256: a content fingerprint used to compare exact files. HEAD: the currently checked-out Git revision. P0–P6: the implementation phases in the linked plan.
- Restricted report: the existing validated submission excluding private conversation text and source identifiers. Portable bundle: the generated skill archive.

## Close-out after resumption

The user resumed this goal on **2026-12-02**. The final acceptance/invariant reviews and exact-current repository gate passed: 482 Python tests, 100 browser/Node tests, both portable builds, 14 syntax checks and zero privacy findings over 244 maintained files/archive contents. Pi protection and all 82 bundle members were independently verified. The [verification record](2026-12-02-common-harness-verification.md) and [plan checkpoint](../proposals/2026-12-02-common-harness-implementation-plan.md#execution-checkpoint) now record completion. Changes remain local and uncommitted. The historical pause and original resume steps below are retained as context; their outstanding actions have been completed.

## Historical stop point

Prepared at the user's request on **2026-12-02, approximately 22:00 Asia/Shanghai**. Implementation was paused for travel with final close-out review and verification still pending at that time.

Repository: the `FBN-demo` Git checkout containing this report.

Branch: `harness-common-implementation-codex-opencode-dsh`.

HEAD: `8dccb3a484f6fb3bba6013fdfbb61ad7437faf94`.

All changes remain local and uncommitted, including the originally untracked proposal. Preserve the current working tree. No commit, push, merge, deployment or external publication was performed. All delegated tasks have finished; dedicated test clients are closed and owned fixture processes were confirmed stopped. No live evaluator job remains running.

## What is implemented

Codex, OpenCode and DSH now use thin host adapters and one shared invocation controller around the existing `run_session_analysis` workflow. The adapters own the actual receiving conversation, a frozen pre-invocation work boundary, grouped feedback, cancellation and publication. The model supplies save controls rather than selecting a conversation.

Shared additions are `live_input.py`, `invocation.py`, `runner_protocol.py` and `mcp_peer.py` under `fbn/session_analysis/`. They retain private data in memory, validate source freshness, reject stale or cross-run feedback, withhold automatic verdicts before feedback, and coordinate cancellation with atomic saving. Evaluator transport cancellation was added without replacing the existing engine or legacy launcher protocol.

- **Codex:** `codex_adapter.py` plus `integrations/codex/` use the trusted host hook and independent tool metadata. Exact transcript prefixes exclude the active invocation. Missing or mismatched binding fails closed.
- **OpenCode:** the existing tool uses the same frozen local service for source export, native forms and interruption. Nested CLI export was removed from the preferred path after an actual-host failure demonstrated that it could abort the active tool.
- **DSH:** `.dsh/plugins/fbn-session-analysis/index.mjs` and `dsh_adapter.py` use the receiving native command, exact command boundary, native questions and host lifecycle. Existing inspect/run and saved-export paths remain documented compatibility routes.
- **Packaging/docs:** the portable builder includes maintained native resources; usage, architecture, development and thin skills were updated. Generated archives remain ignored.

Evaluator settings and report formats are unchanged: Codex/Pi use `gpt-6-luna` with medium reasoning; OpenCode/DSH use `deepseek-v4.1-flash` with high reasoning through OpenCode Go. Pi-specific implementation remains unchanged.

## Verification reached

| Check | Result at pause |
|---|---|
| Full repository gate after the final shared capture fix | **482 Python tests and 100 browser/Node tests passed**, both portable builds passed, 14 JavaScript syntax checks passed, privacy scan had zero findings over 240 maintained files/archive contents. Exit 0. |
| Codex real evaluator | Two actual concurrent native conversations passed: one saved report verified against its tool result, one no-save preview, correct source/work usage/feedback ownership, all stages and two evaluator requests per run. |
| Codex native lifecycle | All five natural-prompt cases passed with a fixture evaluator: skip, dismiss, cancel, output permission denial and host shutdown. Zero real FBN semantic requests; archive/client/owned-process cleanup confirmed. |
| OpenCode | Actual native source/tool/form/save path passed with the configured real evaluator. Eight native fixture cases and concurrent conversation separation passed. |
| DSH | Actual native command/session/question/revalidation/save path passed with the configured real evaluator. Fixture cases include concurrency, skip/dismiss/cancel, real output denial and actual host-root disposal. |
| Portable artifact | `output/build/fbn-session-analysis.zip` rebuilt; all **82 members match maintained source**. Extracted DSH bridge and Codex server/catalog checks pass outside the checkout. |
| Latest helper-only diagnostics | 29 focused Codex adapter/peer/smoke tests passed after the last test-driver diagnostic changes; no production edits followed. |

The full gate log is `/private/tmp/fbn-common-harness-final-verified-check.log`. Temporary logs may disappear after a restart. Durable public-only records were copied into [the evidence directory](common-harness-evidence-2026-12-02/): [Codex real run](common-harness-evidence-2026-12-02/codex-strict-native.json), [Codex natural-prompt matrix](common-harness-evidence-2026-12-02/codex-native-matrix.json), and [OpenCode real run](common-harness-evidence-2026-12-02/opencode-live.json). Detailed outcomes are in [the verification record](2026-12-02-common-harness-verification.md).

## Last fix and important uncertainty

The final audit reproduced an earlier-call filtering bug: a native Codex FBN call invoked in natural language could be counted as original work in a later run. The earlier lifecycle driver used an explicit skill prefix, which hid that case.

`input.py` now recognises exact executed FBN tool records, including the actual installed host's `item_completed` / `McpToolCall` with server `fbn` and tool `summarize_current_session`. It excludes the owning control turn. It preserves ordinary discussion and shell tests that merely mention the tool. Two regression tests in `test_capture.py` cover exclusion and preservation; Pi's invocation matcher and reader branch were untouched. The subsequent natural-prompt actual-host matrix passed, retaining exactly the two original work messages across repeated native FBN calls.

Two earlier natural-prompt attempts stopped at `output_permission_denied` before any evaluator request or form. The final diagnostic run passed all cases with the same authorised launch permissions and no production/security change. The earlier cause is **unproven**. Keep this recorded uncertainty; successful rerun is not proof of its cause. No known remaining production defect was identified.

## Pi and scope guardrails

Protected hashes still match baseline:

| File | SHA256 |
|---|---|
| `.pi/extensions/fbn-session-analysis.ts` | `7d7f9e11253952fd3c486144282f755d4a3a69a4b9d166b3f78a263bbaf84017` |
| `fbn/session_analysis/capture/pi.py` | `2bd27628e7984db521e86f8d108c520082f64574e49a1ca602f86b6dc5d62ff3` |
| `tests/session_analysis/test_pi_capture.py` | `61de081739e630cd57cde1c6ee919560d3c074519bd34e4e1ce929377bfa273f` |

Pi-only shared reader, skill and usage sections also match baseline. Evaluator configuration, submission schema, legacy CLI and launchers are unchanged. No agent modified credentials, billing, security modes, writable roots or persistent normal-profile registration. The user manually reviewed the exact FBN hook; fresh clients confirmed it enabled and Trusted. **Do not ask for this review again unless the hook definition changes.**

Native runtime checks did not render graphical windows. Provider-reported model identity does not independently verify provider internals. The strict Codex real-run driver did not confirm its archive requests succeeded; host-managed fictional transcripts may remain. Do not delete or rewrite native logs to tidy them. OpenCode Go cancellation during connection opening remains bounded by the configured request timeout.

## Original resume sequence (completed)

1. Read this report, the [plan/checkpoint](../proposals/2026-12-02-common-harness-implementation-plan.md), the [verification record](2026-12-02-common-harness-verification.md) and repository `AGENTS.md`. Check the current branch/status and preserve all changes. Continue the existing goal when the user resumes it; do not restart discovery.
2. Review the final structural Codex control exclusion against the natural-prompt evidence and close the final acceptance audit. Earlier audit completion predated this last fix; its full tests and actual-host matrix now pass.
3. Run the full repository gate once if exact-current coverage of the last helper-only diagnostics and handoff files is desired: `PYTHONDONTWRITEBYTECODE=1 python3 scripts/check.py`. The latest completed full gate already includes the final production fix. No new real evaluator calls are needed unless a relevant change or concrete concern justifies them.
4. Verify privacy, `git diff --check`, protected Pi hashes/sections and `archive_matches` against current maintained source. Rebuild only if packaged source changed. Refresh the verification record and remaining P6 close-out checkbox.
5. Mark the goal complete only after the closing review passes. Report local changes, per-host verification, Pi protection and remaining limitations. Do not commit, push, merge, deploy or install into normal profiles without further authorisation.

Suggested resume message:

> Resume the existing common harness implementation goal from `docs/history/2026-12-02-common-harness-resume-report.md`. Preserve the current branch and local changes. Finish the final review/checks and close-out; Pi must remain unchanged. Do not repeat successful real evaluator calls unless necessary.
