# FBN current checkpoint

## Glossary

- FBN: FLock Benchmark Network. Task / session: one user objective / one conversation potentially containing several objectives.
- Companion: local metadata capture and reviewed enrichment. Observatory: six task/model dashboard views.
- Skill: reusable summary instructions and portable tools. Generated runtime: code copied from maintained modules for standalone use.
- JSON / CSV / SQLite: structured records / comma-separated tables / local database format.
- CI: automated checks on repository changes. Vercel: the fictional-demo hosting platform.
- Checkpoint: private processing state for frozen task ranges or whole-session revisions.

Updated 22 October 2026, Asia/Shanghai. The repository organization is implemented; functional summary ingestion remains future work.

## Current state

| Status | Area | Evidence and owner |
|---|---|---|
| Implemented | Shared Python organization | `fbn/capture/`, `fbn/summaries/`, `fbn/companion/`; compatibility aliases under `collector/` |
| Implemented | One web tree | Screens under `web/`; a shared source-to-route map preserves all existing browser addresses and hosted build paths |
| Implemented | Portable skill ownership | `skills/fbn-task-summary/`; generated runtime and earlier import aliases; deterministic archive at `dist/fbn-task-summary.zip` |
| Implemented | Grouped verification | All Python tests under `tests/`; `scripts/check.py` covers tests, loader/syntax, runtime/archive and tracked-file privacy |
| Configured | Hosted CI | GitHub workflow uses the complete checker on Python 3.9 and 3.12; no remote run claimed |
| Implemented | Documentation ownership | README entry point; `docs/architecture.md`; operating guides; dated plans and evidence under `docs/history/` |
| Implemented | Local companion | Persistent capture, task splits/links, reviewed feedback and six connected dashboard views |
| Implemented | Task summary v0.2.0 | Detailed private capture, frozen task boundary, narrative, optional feedback and reviewed redacted export |
| Implemented | Offline batch | CSV/JSON links or explicit directories, local saved/archived lookup, stable revisions and isolated recovery; sessions may contain multiple tasks |
| Existing demo | Fictional hosted application | Recorded URL `https://fbn-demo.vercel.app`; current source/deployment parity not claimed by this reorganization |
| Next | Local summary inspection/import | Validate task/session records, display scope/coverage, then join reviewed tasks without duplicate usage or overwriting feedback |
| Later | Broader evidence and service | Task segmentation, generative batch accounts, fuller configuration/attempt history, attributable billing, receiving service and other environments |

## Run and check

```bash
python3 run.py
python3 -m fbn batch-summary --help
python3 scripts/build_skill.py
python3 scripts/check.py
```

The personal companion binds to `127.0.0.1:8775`. It resumes the same ignored `data/local/fbn.sqlite3`. Summary checkpoints, source logs and private outputs were not moved or migrated. Existing `python3 -m collector` and `FBN-summary-skill/scripts/` commands forward to maintained code.

Final migration verification: 99 Python tests and 23 dashboard-loader checks passed, along with all web JavaScript syntax checks and generated-runtime/archive validation. An isolated fictional browser flow saved accepted feedback with score 9, retained it after reload, displayed 9/10 in Community Experience, and returned to the matching task. All four tabs loaded without console warnings/errors. No personal sources were refreshed and no hosted deployment was performed.

## Evidence boundaries

The companion stores metadata; detailed task/session files may include private conversation and tool content. Their checkpoints are independent of the companion database. Whole-session scope is not a reviewed task boundary. A completed/interrupted system turn is not user acceptance. Suggestions and narratives remain separate from reviewed feedback.

The new skill invocation path and earlier path are both recognized as summary-control dialogue. The rule-processing version changes so batch checkpoints can reprocess changed classification behavior; parser format and saved identities remain intact.

## Next action

Use [the architecture](docs/architecture.md) for current paths and [the guides](docs/guides/usage.md) for operations. The next functional slice is a validated, local read-only summary list/detail view. Add task/dashboard projection only after record contracts, revision handling and overlap detection are established. Preserve session scope until task boundaries are reviewed.

Earlier implementation and deployment observations are retained in [the previous checkpoint](docs/history/2026-10-22-checkpoint-before-restructure.md) and [verification history](docs/history/VERIFICATION.md). The unrelated private research brief remains outside this change.
