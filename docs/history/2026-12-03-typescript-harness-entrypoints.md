# Consistent TypeScript harness entry points — 2026-12-03

## Glossary

- FBN: FLock Benchmark Network. Harness: the application hosting a conversation. DSH: DeepSeek Harness Desktop.
- TypeScript: typed JavaScript, stored in `.ts` files. Node.js: the runtime executing the Codex/OpenCode entry points with type stripping. Compiler: the separate tool checking TypeScript types.
- MCP: Model Context Protocol, carrying tool requests and native forms over process streams. Backend: the existing Python implementation behind a TypeScript entry.
- Entry point: the executable file registered with a host. Profile: a host's installed configuration. Fixture evaluator: declared fictional model responses used to test the workflow.
- EOF: end of input. PID: process identifier. Process group: related processes that can receive one termination signal. SIGTERM / SIGKILL: graceful / forced operating-system termination signals. `ps`: the process-inspection utility.
- Restricted report: the validated FBN submission excluding private conversation text and source identifiers. Portable bundle: the generated skill archive. SHA256: a content fingerprint used to compare files.

## Request and resulting layout

Implemented the user's request on branch `harness-common-implementation-codex-opencode-dsh`. All public executable entry points follow Pi's existing structure:

```text
.pi/extensions/fbn-session-analysis.ts        (unchanged)
.codex/extensions/fbn-session-analysis.ts
.opencode/extensions/fbn-session-analysis.ts
.dsh/extensions/fbn-session-analysis.ts
```

The shared Python analysis workflow is retained. Codex/OpenCode's TypeScript entry points start their existing Python MCP backends through one maintained `scripts/harness/python-mcp.ts` launcher. The launcher forwards protocol bytes unchanged, including host-provided source identity and feedback. DSH's native bridge was ported to typed TypeScript, including host, invocation, source, question, result and process-lifecycle interfaces.

The old `.dsh/plugins/fbn-session-analysis/index.mjs` was removed. Codex's authoritative hook and registration notes moved to `.codex/hooks.json` and `.codex/README.md`; the old `integrations/codex/hooks.json` was removed. Controlled Codex inspection/review/test helpers remain under `integrations/codex/`, whose README points to the authoritative registration notes. Hook bytes remain exactly unchanged, with SHA256 `0fd32d10efe101bafd39072617e290552027ac9521d7f08a27ee0de10924ed76`.

## Invocation and setup

| Harness | User invocation | Registered executable |
|---|---|---|
| Pi | `/fbn-session-analysis` | Existing `.pi/extensions/fbn-session-analysis.ts` |
| Codex | Invoke `fbn-session-analysis`; it calls `summarize_current_session` | Node executing `.codex/extensions/fbn-session-analysis.ts`, plus `.codex/hooks.json` |
| OpenCode | `@fbn-session-analysis-opencode` | Node executing `.opencode/extensions/fbn-session-analysis.ts` as server `fbn` |
| DSH | `/fbn-session-analysis` | Native `.dsh/extensions/fbn-session-analysis.ts` extension |

Default saving, `no-save`/preview and explicit output options retain their existing host interfaces. Folder consistency does not create automatic discovery in a host that requires explicit registration. Normal profiles and active applications were not modified or restarted. Existing registrations should use the new TypeScript paths when adopting this layout. See [usage](../usage.md) and [Codex setup](../../.codex/README.md).

Codex/OpenCode require Node.js 22.23+ and Python 3.9+. Their registration uses `node --experimental-strip-types ENTRY.ts`; an absolute Node executable can be configured when the host does not inherit the shell's search path. `FBN_PYTHON` selects Python. The entries locate either the checkout's package or the extracted bundle's `scripts/fbn` package. There are no new production packages or transpilation/build steps. DSH's installed native runtime was verified loading the TypeScript extension directly.

[Node's TypeScript documentation](https://nodejs.org/docs/latest-v22.x/api/typescript.html) explains built-in type stripping and its distinction from compiler type checking. The actual tested runtime was Node v22.23.0. All three new entry points and the shared launcher also passed a separate strict TypeScript 5.9.3 compiler check with Node 22 type definitions, `noEmit`, erasable syntax and explicit `.ts` imports. Compiler packages were installed only into a temporary tooling directory, not as runtime dependencies.

## Verification

| Check | Result |
|---|---|
| Complete repository gate | **485 Python tests and 105 browser/Node tests passed**, both portable builds passed, all maintained syntax checks passed; zero privacy findings across 249 maintained working files/archive contents at that gate. Exit 0. |
| Codex through the TypeScript entry | 30 focused tests and all five actual native fixture cases passed: skip/save, dismiss, cancel, permission preflight and shutdown. Trusted hook, source capture, native forms, report validation and owned-process cleanup were exercised. |
| OpenCode through the TypeScript entry | 14 focused tests and eight actual native fixture cases passed, including saving/preview, skip/dismiss, interruption/timeout, permission denial, shutdown and concurrent form isolation. |
| DSH TypeScript extension | All 11 native adapter tests and the installed-runtime fixture matrix passed, including concurrent sessions, output denial and actual host-root disposal. Three reports each retained three original work turns. |
| Shared launcher | Five executable regressions pass: exact byte preservation/exit codes, sanitised startup failure, cooperative child cleanup, forced cleanup of a separately grouped evaluator ignoring termination, and bounded failure when process inspection is unavailable. |
| Extracted bundle | DSH's native bridge runs both canonical stages with a declared fixture evaluator; Codex and OpenCode's TypeScript entries start their bundled Python servers/catalogs outside the checkout. |
| Pi/compatibility | Protected Pi extension, reader, tests and Pi-only shared sections match baseline `8dccb3a`; evaluator configuration, report schema, legacy CLI and launchers are unchanged. |

Full gate command: `PYTHONDONTWRITEBYTECODE=1 python3 scripts/check.py`. Log: `/private/tmp/fbn-typescript-harness-final-check-20261203.log`. The first full attempt found an archive inventory mistake: adding host aliases would create three `SKILL.md` files. The inventory was corrected to retain one canonical skill while packaging the TypeScript executables; no assertion was weakened.

The final rebuilt `output/build/fbn-session-analysis.zip` contains 85 members exactly matching maintained source and its manifest. After the durable migration report/evidence files were added, the final privacy scan checked 252 maintained working files/archive contents with zero findings; `git diff --check` was clean. All four TypeScript entry paths exist and the removed legacy resource paths are absent.

Actual native checks used disposable profiles and declared fixture FBN evaluators, with zero new real FBN semantic evaluator requests. Codex's outer work/tool turns used existing authenticated execution. The unchanged backend real-evaluator paths were verified in the [original implementation record](2026-12-02-common-harness-verification.md); fixture tests here establish the new entry/transport/lifecycle path, rather than independently proving model availability. Durable public records: [Codex](typescript-harness-evidence-2026-12-03/codex-native-matrix.json) and [OpenCode](typescript-harness-evidence-2026-12-03/opencode-native-matrix.json).

## Shutdown and evidence limits

Review reproduced an orphaned detached evaluator when the first launcher killed only its backend process group. The fixed launcher snapshots owned numeric process identities before EOF and rechecks PID, birth time and group before forced cleanup. It stops acquiring ownership after the backend exits, and handles denied process inspection without raw diagnostics. Cooperative shutdown remains the preferred path. When inspection is unavailable, forced cleanup can stop the backend group but cannot verify separately grouped descendants; it reports `forced_process_inspection_unavailable`. The controlled regression verifies that limitation explicitly rather than claiming universal cleanup.

A failed regression initially left one unresponsive fictional backend; that exact test-owned backend was identified and stopped. The successful final native Codex matrix confirmed its own archive, client, process and report cleanup. Earlier Codex driver attempts exposed model-supplied extra/wrong save arguments and a save-location comparison issue. The driver validates saved JSON against the tool result and compares canonical physical paths; this does not relax production tool validation. A restricted fictional report from an earlier failed attempt may remain outside its expected temporary directory because its location was not retained. No broad search or deletion of user reports/native logs was performed.

Graphical windows were not rendered or inspected. Provider-reported model identity remains distinct from independent attestation. No credentials, billing, permission modes, writable roots or persistent normal-profile registrations were changed. All source changes remain local and uncommitted; no push, merge, deployment or external publication was performed.
