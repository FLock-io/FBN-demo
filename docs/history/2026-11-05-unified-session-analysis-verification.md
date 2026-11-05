# Unified session-analysis verification — 2026-11-05

## Glossary

- FBN: FLock Benchmark Network.
- Worker: the separate model process that generates narrative/evidence and assessment.
- Restricted submission: the locally validated labels, numbers and optional feedback permitted by `fbn-session-submission-1`.
- Private archive: an explicitly requested detailed local record.
- Mocked verification: checks using controlled fictional model responses, rather than a live model.
- Write guard: the macOS operating-system rule denying worker filesystem writes.
- Portable bundle: the generated skill archive tested outside this checkout.

## Initial implementation and mocked verification

The canonical workflow captures in memory, resolves one immutable exact `gpt-6.1-luna` / medium profile, validates the grounded narrative/evidence, assesses the original retained dialogue, and produces the restricted submission. Both save choices default off. In-session feedback uses a same-process handoff and preserves preview identity; batch feedback can be added without rerunning model stages. Existing private storage and old command/import entry points remain compatible.

`python3 scripts/check.py` passed with 302 Python tests and 68 browser-code tests, a temporary portable build, JavaScript syntax checks and a maintained-source privacy scan with zero findings. The extracted-bundle test executes both stages with fictional responses from an unrelated working directory. Skill validation and `git diff --check` also passed. The generated release archive is `output/build/fbn-session-analysis.zip`.

Regression coverage includes save independence; closed schemas at every depth; private markers on success/failure/retry/cancellation; source and hardlink preservation; rollback if a later output fails; overlong and unfinished inputs; cutoff/control exclusion; quote and narrative-reference validation; original-dialogue assessment; model/profile propagation and mismatch rejection; archive provenance/freshness and partial recovery; control-only reuse; exact review matching; preview/feedback identity and stale-export protection.

## Actual browser verification

An isolated loopback application using fictional data displayed the exact evaluator profile and independent unchecked save choices. A fictional restricted submission loaded into the existing reviewer without a private summary copy. Selecting Yes / Neutral / 4 and applying feedback preserved its random record identity, incremented the revision from 1 to 2, and displayed that automatic analysis was not rerun. The downloaded JSON passed the canonical Python validator and matched those answers. The file chooser exceeded its requested timeout before returning, but load/edit/download ultimately completed. A screenshot was saved to `/tmp/fbn-unified-review.png`.

## Initial guarded live smoke result and limitation

The authorized bounded smoke used only fictional session content and the requested profile. Public probes verified that the operating-system guard can execute a harmless command while refusing filesystem writes. The actual Codex worker then failed during startup with an operation-not-permitted condition before producing a model response. A bounded diagnostic retry confirmed the startup denial. No model substitution or personal-session batch was performed.

The adapter now exposes this condition as `adapter_runtime_write_required`; the outer sandbox can separately prevent guard installation and produce `adapter_logging_unverified`. Those error mappings and fail-closed behavior have mocked regression coverage. At that initial check, the live runtime could not initialize under the enforced no-write policy. Exact `gpt-6.1-luna` account access was therefore **unverified**, not demonstrated unavailable. This implementation does not claim successful live model execution or provider-side non-retention.

The restricted contract is locally validated; acceptance by a future network ingestion service has not been established. No upload, push, deployment, global installation or credential/global-setting change was performed.

## Application-level policy follow-up — 2026-11-05

The user subsequently requested application-level no-save without operating-system enforcement. Adapter `codex-memory-2` launches Codex directly, retaining ephemeral sessions, disabled history and application diagnostics, model/tool restrictions, and in-memory request/response pipes. Public schemas/instructions are the only application temporary files. Both output saves remain explicit and independent. Codex-managed runtime files are outside this application guarantee.

The fictional smoke was rerun once with exactly `gpt-6.1-luna` and medium reasoning. The earlier write-blocked startup failure was removed; this invocation returned `model_unavailable` during the narrative/evidence stage. No substitution, repeated model-access probes, submission save or private archive save was performed. That invocation did not verify a complete live workflow because its requested model was unavailable.

After the change, `python3 scripts/check.py` passed with 304 Python tests, 68 browser-code tests, extracted-bundle verification, JavaScript syntax checks and zero maintained-source privacy findings. Application canary tests confirm that payloads and raw errors are absent from application temporary files, arguments and public call metadata. Skill instructions, active guides and browser errors now describe the application-only policy.

## Corrected model and successful live workflow — 2026-11-05

The user explicitly changed the dedicated model to `gpt-6-luna`, keeping medium reasoning. Updated the bundled configuration, resolver, shared workflow checks, active instructions/guides, browser profile and tests. Earlier `gpt-6.1-luna` references above record historical attempts; it is no longer the execution target.

The authorized fictional workflow completed capture, narrative/evidence, assessment, submission validation, batch feedback handling and publication status successfully using two model requests. Public evaluator provenance requested `gpt-6-luna` / medium. There were no retries or reused stages, and both `saved_submission` and `saved_private_archive` were null. Reported evaluator usage was 23,147 tokens, separate from the fixture's original work usage. The runtime did not independently report a served model identity, so that identity remains marked unverified rather than inferred as proof.

The complete verification passed again: 304 Python tests, 68 browser-code tests, extracted-bundle workflow, syntax checks and zero privacy findings. Rebuilt `output/build/fbn-session-analysis.zip`; skill validation and `git diff --check` passed.

## Default restricted submission saving — 2026-11-05

The user enabled submission saving by default. The shared policy, bundled configuration, command and browser form now save validated restricted JSON under `data/local/task-summary-YYYY-MM-DD/<session-label>-<random-id>.json`, using Asia/Shanghai for the date. `--session-name` supplies an indicative filename label; otherwise the source filename supplies it. `--save-submission` accepts an optional explicit file, `--submission-root` changes the automatic root, and `--no-save-submission` opts out. Private archives still require explicit opt-in. In-session publication still waits for a feedback reply or explicit skip.

Controlled fictional tests verified automatic paths, timezone rollover, safe labels, distinct rerun files, later feedback updating the same export, source preservation, and no default writes on failure or pending feedback. Tests used temporary roots and did not create personal session records. The complete gate passed with 316 Python tests, 70 browser-code tests, extracted-bundle verification, syntax checks and zero privacy findings. The portable bundle was rebuilt and skill validation passed. No additional live model request was needed for this persistence-only change.

## Obsolete source-folder removal — 2026-11-05

At the user's request, removed the obsolete `fbn/task_summary/` and `fbn/task_analytics/` forwarding directories. Migrated callers, tests, launchers and packaging to canonical `fbn/session_analysis/` modules and updated deployment exclusions to the canonical skill path. Duplicated fictional examples were checked against their canonical copies before removal. Public commands, active browser/test folders, private records and storage locations remain supported; historical invocation recognition remains in the parser.

The complete gate passed after removal: 316 Python tests, 70 browser-code tests, independent extracted-bundle execution, syntax checks and zero privacy findings. The rebuilt bundle excludes both removed packages. No model run, upload or deployment was performed for this source cleanup.
