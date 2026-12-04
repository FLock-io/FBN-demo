# Common harness implementation verification — 2026-12-02

## Glossary

- FBN: FLock Benchmark Network. Harness: the application hosting a conversation. DSH: DeepSeek Harness Desktop.
- Evaluator: the separately configured model assessing captured work. Fixture: declared fictional work or model responses used in testing.
- Native runtime: the installed host's executable services; this does not imply that its graphical interface was rendered or inspected.
- MCP: Model Context Protocol, used by local tools and structured forms. CLI: command-line interface. Hook: host integration at a defined event. Runtime binding: trusted host session, turn and call identity.
- Control activity: FBN's own invocation, feedback and helper activity, excluded from the original work being assessed.
- Restricted report: the existing allowlisted submission, excluding private source content and identifiers. Token usage: recorded model metering, separate from original work usage.
- Pi: the reference harness whose implementation and behaviour are protected. Fingerprint: a content digest used to compare exact source files.
- SHA256: Secure Hash Algorithm with 256-bit output, used for source fingerprints. DNS: Domain Name System, translating network hostnames. EOF: end of input.
- Explicit skip / dismissal: a deliberate unanswered rating / closing or losing a question without choosing skip. Only the former supplies valid skipped feedback.

## Revision and scope

Subsequent change: the [2026-12-03 TypeScript migration](2026-12-03-typescript-harness-entrypoints.md) standardises the current entry points under `.codex/extensions`, `.opencode/extensions` and `.dsh/extensions`. This record preserves the original implementation's evidence and package counts; use the later record and current usage guide for setup.

Branch: `harness-common-implementation-codex-opencode-dsh`, based on `8dccb3a484f6fb3bba6013fdfbb61ad7437faf94`, with reviewable local changes. No commit, push, merge, deployment or external publication was performed.

The common live input, invocation controller, versioned runner and bidirectional MCP peer reuse `run_session_analysis`. Codex uses a hook-only source binding; OpenCode uses its runtime metadata and one frozen active service; DSH uses its native receiving agent and exact command event. Evaluator configuration and strict saved-report formats remain unchanged.

The [implementation plan](../proposals/2026-12-02-common-harness-implementation-plan.md) is the completion specification. Implementation and verification are complete after the user resumed from the [pause report](2026-12-02-common-harness-resume-report.md). All three real evaluator paths, native lifecycle matrices and final acceptance/invariant reviews pass. The final structural Codex control-turn fix passed regression tests, the natural-prompt actual-host matrix and the exact-current full repository check. The user completed the normal hook review, with trust independently confirmed in a fresh client.

## Evidence by harness

| Harness | Implementation and controlled evidence | Remaining requirement |
|---|---|---|
| Codex `0.171.0-alpha.13.2` | Trusted hook → bound source → real evaluator → native feedback passed concurrently for two conversations, including one verified saved report and one no-save preview. The actual-host skip/dismiss/cancel/permission/shutdown fixture matrix passed with natural prompts after structural exclusion was fixed. | No remaining implementation/verification gate identified. Graphical rendering was not exercised. |
| OpenCode Desktop runtime `2.3.2` | 30 focused tests, eight actual-host fixture cases, and one actual-host run with the pinned real evaluator passed. | No remaining runtime/evaluator gate identified. Graphical rendering was not exercised. |
| DSH installed runtime `0.2.2-rc.2` | Native command/session/question services, overlapping fictional conversations, answer/skip/dismiss/save/cancel/permission/shutdown cases, and one real evaluator run passed. | No remaining runtime/evaluator gate identified. Graphical rendering was not exercised. |

### Codex

The installed host supplied independently injected call, thread, session and turn metadata. Normal model calls cannot populate the hook-only binding endpoint. Component probes validated native form ownership across two simultaneous fictional conversations and exact source capture against the host-returned transcript: one prior work turn and two messages retained; the probe turn excluded.

Two regression cases reproduced timestamp-based boundary errors: tied prior completion/current invocation times and later records with clock-skewed timestamps. The adapter now uses one stable read and the exact raw prefix before the unique invocation marker, through the shared `capture_codex_prefix` helper. Both regressions and the post-fix installed-host source probe passed.

Initial summary calls with the untrusted hook correctly stopped before evaluation, feedback or saving. The user subsequently completed normal exact-definition review through [the dedicated helper](../../integrations/codex/review_hooks.py). A fresh client independently reported the exact definition enabled and trusted, with hash `sha256:a0e6399dd470c4030b6fee065e9cdfa45f502ec8a55a75a5b07dfcc78aa1a80a`; that audit made zero model requests and cleaned up its own empty fictional thread/client. No trust bypass, agent security-setting edit or forged runtime binding was used.

The initial smoke driver's preview-only/form-count success condition was weaker than the publication gate. The strengthened driver passed its actual native run with terminal exit `0`. Both concurrent conversations completed every canonical stage, validated the strict submission schema and recorded two evaluator requests with evaluator `gpt-6-luna`/medium. Each retained exactly one original work turn and two messages, matching its pre-invocation native usage and source coverage. Distinct original work effort settings (low and medium), controlled feedback scores (4 and 2), receiving threads and result identities stayed correctly paired. Exactly two native grouped forms appeared. The saved report's file contents matched the tool submission; the other invocation returned a no-save preview. Both reports excluded fictional private source markers and identifiers.

`python3 -B integrations/codex/smoke.py --fixture-evaluator` then passed five cases through the actual host and production hook, binding, reader, controller and native forms. Only FBN model drafting was replaced by a declared fixture evaluator; outer Codex work/tool turns used existing authentication. Explicit Skip saved a validated report with null ratings. Dismissal deferred without saving. Native `turn/interrupt` cancelled without saving and released the controller. A protected output destination failed before any evaluator stage or form. Closing the dedicated host with a native form pending published nothing and stopped its owned fixture processes. Repeated FBN control turns remained excluded: every fixture stage retained exactly the two original work messages. This matrix made zero real FBN semantic evaluator requests.

The final natural-prompt matrix confirmed the installed host's exact typed tool-record shape, matching the structural reader fix. Every later fixture stage still retained only the two original work messages. Two preceding attempts failed at output permission preflight, before evaluation; the successful rerun used the same launch permissions with no production/security changes. Their cause was not established.

Public-only execution records were copied into [the durable evidence directory](common-harness-evidence-2026-12-02/). The matrix confirmed its own conversation archive, dedicated client closure and owned-process cleanup. The originally recorded temporary files were `/private/tmp/fbn-codex-strict-native-evidence.json` and `/private/tmp/fbn-codex-native-matrix-evidence.json`.

Probe cleanup requests target only the fictional conversations created by each probe, and dedicated clients were closed. The strict driver's archive cleanup currently does not establish archive success when the host returns an error, so no stronger deletion/archival claim is made. No original conversation or native log was edited. Host-managed fictional transcripts can remain as normal runtime state.

### OpenCode

The reproducible driver is `python3 -B scripts/smoke_opencode.py --fixture-evaluator`, or `--live-evaluator` for real FBN evaluation. It starts a dedicated service with temporary data/config/state/cache directories and a declared fictional work-model endpoint. The actual host invokes the registered FBN tool and injects session metadata; the driver does not fabricate that binding.

The fixture matrix covers answered, explicit skip, dismissal, preview, interruption, timeout, output permission failure and dedicated host shutdown. Overlapping active calls reject cross-session form replies and retain their own source/answers. Timeout, interruption and dismissal leave no pending native forms; unsuccessful cases do not save reports. The normal profile remains untouched.

An actual-host A/B test found that nested CLI export could recover stale tool calls and abort the active summary. The preferred path now reads the authenticated export API of the same frozen local service used for interruption and native session-owned forms. The tested legacy MCP elicitation fallback did not establish active-session ownership and is not used for OpenCode feedback.

The real evaluator run exited `0`, saved one validated restricted report for three original work turns, and completed exactly two evaluator requests. Reported evaluator: `deepseek-v4.1-flash`, requested reasoning `high`, transport `opencode-go-chat`, model identity `reported_match`. Metering was 5,899 input tokens and 8,109 output tokens, including 6,703 reasoning output tokens; total 14,008, with nonpartial recorded evaluator usage. Source coverage remained `partial` rather than being promoted to complete. Source markers and control activity were excluded, and pending forms after the controlled answer were zero.

The real evaluator check had one invocation. Concurrent conversation ownership was proved separately by the actual-host fixture matrix, not by that single real-evaluator invocation. Temporary reports/profile directories were removed and the dedicated backend stopped. Public-only detail was retained during execution at `/private/tmp/fbn-opencode-live-evidence-2026-12-02.json`.

### DSH

The reproducible fixture command is `python3 -B -m tests.session_analysis.dsh_runtime_smoke`. The real evaluator command was:

```bash
python3 -B -m tests.session_analysis.dsh_runtime_smoke --live-evaluator --timeout 600
```

It exited `0` with one grouped native question set, one validated restricted report, three work turns and evaluator `deepseek-v4.1-flash`, through the unchanged configured high-reasoning profile. Native command capture, question ownership and source reobservation occurred in the installed runtime. The temporary home/profile/reports were removed; no active Desktop instance or normal profile was changed.

The initial sandboxed attempt stopped before questions because DNS was unavailable. The same authorised test passed with narrow network escalation. No model substitution was used. Separate fixture tests covered overlapping conversations with distinct source-model tags and controlled scores, explicit skip, dismissal and cancellation. A later test-driver diagnostic correction exposes only public failure codes and did not require another real evaluator run.

The final actual-runtime fixture matrix also exercised output permission denial and host shutdown. A disposable read-only directory returned `output_permission_denied` before any question or evaluator request, with no report. Disposing the real host root while feedback was pending aborted its question, stopped every owned fixture child process and published nothing. Both cases passed in `python3 -B -m tests.session_analysis.dsh_runtime_smoke --timeout 90`, alongside the existing lifecycle cases; these used declared fixture evaluators and did not repeat the successful real Go evaluation.

## Shared checks and packaging

The initial baseline passed 398 Python tests and 89 browser/Node tests before implementation. The exact-current close-out gate after resumption passed 482 Python tests, 100 browser/Node tests, both temporary portable builds, 14 maintained JavaScript syntax checks and the privacy scan over 244 maintained files/archive contents with zero findings. Command: `PYTHONDONTWRITEBYTECODE=1 python3 scripts/check.py`. The terminal exit code was `0`; the log is `/private/tmp/fbn-common-harness-resumed-closeout-check.log`. This includes the structural Codex control-turn fix, final helper diagnostics and durable handoff/evidence files. Earlier successful real evaluator runs were not repeated during close-out.

Codex registration reserves 1,800 seconds, covering bounded evaluator retries, the separate 600-second feedback allowance and cleanup. A resource regression derives that requirement from the actual defaults and verifies the registration contains no sandbox/approval-policy overrides. This changed only registration resources, not the hook definition or live-tested canonical workflow; the current archive was rebuilt afterward.

The first integration gate exposed a test-harness import-name defect: subprocess tests used a discovery-dependent module name. All 19 failure instances were traced to that one launcher line. A stable fully qualified module name fixed it; no assertions or cases were removed. The corrected discovery-mode tests and subsequent full gate passed.

New shared tests exercise actual process pipes, private source verification, malformed/oversized messages, EOF, timeout, atomic publication/cancellation, duplicate/stale feedback, reverse-order forms, duplicate active MCP IDs and owned evaluator process-group cleanup. Two runner teardown defects were fixed and covered: a blocked buffered input reader at interpreter shutdown and a listener left waiting when initial output failed.

The extracted-bundle test executes the native DSH bridge through both canonical stages with a declared fake evaluator outside the checkout, and starts the bundled Codex tool server/catalog without source-checkout imports. Registration resources are copied only into the generated archive from their maintained owners. The current local artifact is `output/build/fbn-session-analysis.zip`, rebuilt after the final helper changes; all 82 members exactly match the maintained-source inventory and manifest. Fixture-only server/matrix resources remain in tests and are not distributed. Generated archives remain ignored and are not committed.

## Pi and compatibility audit

Protected source fingerprints still match the execution baseline:

| File | SHA256 |
|---|---|
| `.pi/extensions/fbn-session-analysis.ts` | `7d7f9e11253952fd3c486144282f755d4a3a69a4b9d166b3f78a263bbaf84017` |
| `fbn/session_analysis/capture/pi.py` | `2bd27628e7984db521e86f8d108c520082f64574e49a1ca602f86b6dc5d62ff3` |
| `tests/session_analysis/test_pi_capture.py` | `61de081739e630cd57cde1c6ee919560d3c074519bd34e4e1ce929377bfa273f` |

Those diffs are empty. Pi-only shared reader and skill/usage sections match the baseline, and evaluator configuration, submission schema, legacy CLI and launcher files have no diff. Existing Pi tests pass. Shared infrastructure keeps the legacy subprocess and launcher paths when no new lifecycle is requested. Claude source/extracted-bundle validation checks also pass.

The closing acceptance review independently matched the installed Codex tool-record shape to the structural predicate, confirmed ordinary discussion/shell tests remain work, and checked packet/fingerprint stability and natural repeated-call evidence. The invariant review confirmed all 82 archive members and manifest match maintained source, and all 11 changed/new Markdown documents have near-top glossaries. Preferred host guidance delegates to the common workflow; documented compatibility entry points remain available. Every plan phase is checked complete.

## Limits

These are native runtime/service checks, not rendered Electron window checks or installation into the user's normal profiles. Provider-reported model identity is not independent proof of provider internals. A cancelled OpenCode Go request still opening its connection remains bounded by its configured request timeout; later stages and publication are prevented, but provider processing cannot be guaranteed to stop. Application-managed private data stays in memory unless an explicit archive is requested; host-managed runtime files remain outside that guarantee.
