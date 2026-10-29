# FBN current checkpoint

## Glossary

- FBN: FLock Benchmark Network. Task / session: one user objective / one conversation potentially containing several objectives.
- Companion: local metadata capture and reviewed enrichment. Observatory: the consolidated model dashboard.
- Skill: reusable summary instructions and portable tools. Generated runtime: code copied from maintained modules for standalone use.
- JSON / CSV / SQLite: structured records / comma-separated tables / local database format.
- CI: automated checks on repository changes. Vercel: the fictional-demo hosting platform.
- API: an interface through which software requests a service. Model inference: an automatic interpretation, separate from reviewed feedback.
- Checkpoint: private processing state for frozen task ranges or whole-session revisions.
- Work turn: one recorded parent assistant work cycle. Configuration: a reported model and reasoning effort pair. Window: a rolling elapsed period ending at the displayed analysis time.
- Content policy: storage rules; `text-tools-v1` omits encoded image contents and repeated command output.

Updated 25 October 2026, UTC. Source-aware instruction extraction is implemented; functional summary ingestion remains future work.

## Dashboard consolidation · 29 October

The one-page dashboard combines rolling configuration usage, reviewed session feedback, a transparent adjustable aggregate, and comparison of up to three configurations. Captured-task category outcomes remain a separate cohort. Individual source values, missing data, sample counts and mixed-session overlap are visible; the community example is fictional. Legacy dashboard routes lead to the consolidated page. Run `python3 run.py` and open `/observatory/index.html`. This local change is not deployed.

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
| Implemented | Instruction extraction rules-v3 | Structured source kinds and context envelopes; mixed requests preserved; excluded/unknown decisions retain source references, ranges and hashes |
| Implemented | Saved-snapshot re-extraction | Separate output directory, no prior-version copies, stable identities and incremented revisions; original usage and checkpoints preserved |
| Existing demo | Fictional hosted application | Recorded URL `https://fbn-demo.vercel.app`; current source/deployment parity not claimed by this reorganization |
| Implemented | 01 Summary skill & JSON reader | Existing `/plugin.html` route; local file/drop/paste reader, text-safe detail rendering, field notices, source/revision/coverage, reset and navigation clearing; no database import |
| Implemented | Independent session analytics | [Standalone package](session-analytics/README.md); two-stage conceptual review completed on all 35 sessions in the current Codex conversation; exact quotes and private reports validated; demo import remains separate |
| Implemented | Folder session review | Usage enrichment integrates local folder review; hosted browser reader exports ratings without uploading session files |
| Next | Reviewed task/dashboard import | Establish record contracts and overlap detection before joining reviewed tasks without duplicate usage or overwriting feedback |
| Later | Broader evidence and service | Task segmentation, generative batch accounts, fuller configuration/attempt history, attributable billing, receiving service and other environments |

## Run and check

```bash
python3 run.py
python3 -m fbn batch-summary --help
python3 scripts/reextract_sessions.py --help
python3 scripts/build_skill.py
python3 scripts/check.py
```

The personal companion binds to `127.0.0.1:8775`. It resumes the same ignored `data/local/fbn.sqlite3`. Summary checkpoints, source logs and private outputs were not moved or migrated. Existing `python3 -m collector` and `FBN-summary-skill/scripts/` commands forward to maintained code.

Final migration verification: 99 Python tests and 23 dashboard-loader checks passed, along with all web JavaScript syntax checks and generated-runtime/archive validation. An isolated fictional browser flow saved accepted feedback with score 9, retained it after reload, displayed 9/10 in Community Experience, and returned to the matching task. All four tabs loaded without console warnings/errors. No personal sources were refreshed and no hosted deployment was performed.

## Evidence boundaries

The companion stores metadata; detailed task/session files may include private conversation and tool content. Their checkpoints are independent of the companion database. Whole-session scope is not a reviewed task boundary. A completed/interrupted system turn is not user acceptance. Suggestions and narratives remain separate from reviewed feedback.

The new skill invocation path and earlier path are both recognized as summary-control dialogue. The rule-processing version changes so batch checkpoints can reprocess changed classification behavior; parser format and saved identities remain intact.

25 October sample verification: all 35 saved session snapshots re-extracted to revision 2 under ignored local storage; 18 known injected records excluded, 188 → 170 user records, and initial requests corrected in all 17 affected sessions. Original input snapshots remain intact; the redundant archived copies were later removed at the user's request. Usage totals stay 367,524,361 tokens across 152 work turns, including the existing partial-coverage session. This reprocesses saved text: 28 original source logs are no longer available locally, so it does not establish fresh capture or recover missing metadata. All 17 affected initial requests and five unaffected sessions were inspected; genuine retained requests/order are unchanged.

Current verification: `python3 scripts/check.py` passed 113 Python tests, 23 dashboard checks, all web JavaScript syntax checks, portable runtime/archive validation and tracked-file privacy (zero findings). Its five HTTP tests required local loopback permission; the initial sandbox-only run could not bind ports. The seven new task files also passed a separate privacy scan. No dedicated lint/type-check configuration exists; `git diff --check` passed. No push, deployment, model/API run or upload was performed.

Latest storage update (25 October): `text-tools-v1` omits embedded images and stores identical command-output fields once with aliases. Re-extraction creates no prior-version copies. The 35 current saved summaries were compacted and 35 verified archived copies removed: 310,218,023 → 38,380,433 bytes (about 88% smaller). All fields outside conversation, including usage, configuration, reviewed feedback and revisions, remained equal; token total stays 367,524,361. Capture/summary checks passed 84 tests; skill validation, an extracted portable-runtime check, archive synchronization, privacy checks and whitespace checks passed.

Summary-reader verification (25 October): the complete checker passed 117 Python tests and 31 JavaScript checks (including eight reader tests), syntax/archive validation and tracked privacy with zero findings. All 35 current actual summaries rendered in the network/storage-blocked test environment, with no field notices. Mac Chrome verified sanitized paste/display and desktop/mobile layout without horizontal overflow. At the user's direction, the Mac Codex in-app browser completed real file selection/display for the sanitized fixture and an actual rules-v3 session, invalid JSON/schema, missing fields, repeated file selection, reset, and navigation/history clearing; no application console errors occurred. Escape during selection retained the existing view. The earlier Chrome extension configuration blocker required no permission change. Native OS drag-drop was not exercised; its handlers and empty-selection cancellation passed focused tests. Preview: `http://127.0.0.1:8775/plugin.html`, using isolated preview data; it depends on the running Mac Python process. Enrichment source files were unchanged; no publication or external upload occurred.

## Next action

Publication checkpoint (25 October): application commit `8d7d7e4` is deployed READY to the existing production site at `https://fbn-demo.vercel.app/plugin.html`. Main also includes the test-only Python 3.12 isolation repair `298cd8c`; all 54 uploaded application files are byte-identical to that main revision, so no duplicate application deployment was needed. GitHub Actions passed for Python 3.9 and 3.12. Local checks passed 117 Python tests, 31 JavaScript checks and a 141-file privacy scan with zero findings. Mac Codex IAB verified the hosted reader with the sanitized fictional fixture and the unchanged six-session fictional enrichment view. No private summaries were used on the hosted page. Existing access settings are unchanged; the project has no Git integration, so this update used the existing CLI project link.

Use [the architecture](docs/architecture.md) for current paths and [the guides](docs/guides/usage.md) for operations. Local selected-file inspection is now available in tab 01. Add task/dashboard projection only after record contracts, revision handling and overlap detection are established. Preserve session scope until task boundaries are reviewed.

The 25 October [analytics implementation](session-analytics/README.md) is separate under `session-analytics/`, with no summary-skill, companion or demo imports. At the user's direction, all 35 baseline sessions were reviewed in two sequential passes in this conversation, using session-reported **gpt-6.1-sol with high reasoning requested**, without API setup. Results are private under `data/local/session-analytics/gpt-6.1-sol-high-session-20261025/`; validate with `python3 session-analytics/run.py validate --output-dir data/local/session-analytics/gpt-6.1-sol-high-session-20261025`. All 171 quotes validate and baseline fingerprints are unchanged. Observed indicators: 26 sessions request changes, 15 corrective messages across 8 sessions, 19 sessions have multiple objectives; final acceptance and whole-task success remain unknown in all 35. One negative satisfaction label is a contextual inference. The two logical passes share this conversation's context; they are not independent model jobs, and per-stage usage/model identity are not independently attested. The portable summary bundle remains unchanged. Next: inspect the local report and calibrate ambiguous labels before dashboard import; preserve unknown outcomes and session scope.

Analytics activity update: the pilot and reports now begin with model/effort work-turn and distinct-session counts for rolling 7/30/60-day windows. Each session counts once per configuration used in the window; mixed-session counts overlap. At 25 October 2026, 20:08:24 Asia/Shanghai, the 35-session baseline contains respectively 15/5, 91/20 and 141/32 turns/sessions; all 152 source turns have clocks and configuration mappings. Regenerate with `python3 session-analytics/run.py report --output-dir data/local/session-analytics/gpt-6.1-sol-high-session-20261025 --as-of 2026-10-25T20:08:24+08:00`. No new LLM review is required. All 39 focused tests pass, including date boundaries, repeated/mixed configurations and missing metadata. The portable summary archive remains separate.

Earlier implementation and deployment observations are retained in [the previous checkpoint](docs/history/2026-10-22-checkpoint-before-restructure.md) and [verification history](docs/history/VERIFICATION.md). The unrelated private research brief remains outside this change.

26 October: Usage enrichment includes Session review · local folder, sharing validation and review files with `scripts/review_batch.py`. Local use saves directly beside summaries. Hosted use reads a browser-selected folder in memory and downloads ratings; selecting a folder containing the downloaded review file resumes saved answers. Questions: use Yes/No, satisfaction Positive/Neutral/Negative, worked score 1–5. Folder sessions remain separate from captured-usage and dashboard totals.
