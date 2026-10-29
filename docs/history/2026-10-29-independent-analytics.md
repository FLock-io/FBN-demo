# Independent session analytics

## Glossary

- Session: one saved conversation, which may contain several tasks.
- Work turn: one selected parent assistant work cycle, potentially containing many user/assistant messages and tool calls.
- Configuration: a reported model and reasoning effort pair. Window: a rolling elapsed period ending at the displayed analysis time.
- LLM: a large language model interpreting the retained conversation.
- Acceptance / satisfaction / success: willingness to use a result / appraisal of assistance / whether the objective worked.
- Evidence: an exact quote and its location in an unchanged input summary.
- Annotation: an automatic interpretation, kept separate from reviewed user feedback.
- JSON / CSV / HTML: structured records / tabular text / a standalone browser report.
- CLI: a command-line interface. Codex: the authenticated model runtime used by the optional model adapter.
- API / Responses API: an application programming interface / OpenAI's direct model endpoint, authenticated with an API key separately from a ChatGPT login.
- Contract: fixed fields and validation rules for structured model responses.
- Fingerprint: a content hash detecting changed inputs. Cache: saved reusable model results.
- Cohort: sessions grouped by category or reported configuration. Coverage: how much evidence or labeling is available.

This package reads finalized `fbn-session-summary-1` files and produces separate automatic session annotations, indicators, evidence reports, and dashboard gaps. It imports no code from `fbn/`, the summary skill, or the demo pages, and writes no application database. Python 3.9+ and its standard library are sufficient. Optional automated model execution uses either an installed, authenticated Codex CLI or the direct OpenAI Responses API adapter; the completed pilot used this conversation's model.

## Completed conceptual pilot

All **35 baseline sessions** were analyzed in **two logical passes in the current Codex conversation**, at the user's direction, using the session-reported **gpt-6.1-sol** model with **high reasoning requested**. This needs no API setup. These were sequential reviews sharing conversation context, not independent model jobs. Served-model identity and per-stage tokens/cost are not independently attested.

The pilot read all 777 retained messages with **zero raw tool-output excerpts** and no attachment contents. All **171 quotes** validate exactly and source fingerprints are unchanged. Labels remain unreviewed model interpretations; quote validation does not measure their accuracy.

Private results: `data/local/session-analytics/gpt-6.1-sol-high-session-20261025/`. Read `pilot-review.md` for the two-stage example or `report.html` for expandable evidence. Revalidate or regenerate without a model request:

```bash
python3 session-analytics/run.py validate \
  --output-dir data/local/session-analytics/gpt-6.1-sol-high-session-20261025
python3 session-analytics/run.py report \
  --output-dir data/local/session-analytics/gpt-6.1-sol-high-session-20261025
python3 -m unittest discover -s session-analytics/tests -v
```

## Model and reasoning activity

The first section of `pilot-review.md`, `report.md` and `report.html` shows work turns and distinct sessions for every reported model/effort pair over the last **7, 30 and 60 elapsed days**. `indicators.json` includes the same structured statistics; `configuration-activity.json` and `.csv` provide dedicated outputs.

Count each recorded parent work turn once using the summary's ordered configuration segments. Date it by its first retained message timestamp, falling back to a tool timestamp only when no message timestamp exists. Missing turn ordinals never shift later configuration assignments. Missing settings remain unknown; missing clocks are excluded from date windows and reduce coverage. These are deterministic metadata calculations, requiring no additional model review.

Each session counts once **per configuration with a qualifying turn in that window**. A repeated high → max → high sequence therefore contributes two high turns but one high session. Sessions using several configurations appear in several rows, so row session counts cannot be added to obtain the distinct-session total. An older session can contribute recent turns; filtering uses turn clocks, not the session's start/end dates. The population remains the selected baseline, not all account history.

Report generation defaults to the current time in `Asia/Shanghai`. For a reproducible endpoint:

```bash
python3 session-analytics/run.py report \
  --output-dir data/local/session-analytics/gpt-6.1-sol-high-session-20261025 \
  --as-of 2026-10-25T20:08:24+08:00 --timezone Asia/Shanghai
```

All 152 baseline turns have timestamps and known model/effort mappings. At that endpoint the windows contain 15 turns / 5 sessions, 91 / 20, and 141 / 32 respectively. Source histories still have partial coverage. Existing analysis records are supported by rereading fingerprint-verified source metadata, without rerunning either LLM stage.

## Optional automated execution

The completed pilot needs no further setup. The adapter below is an optional path for future unattended batches; the CLI's model catalog may differ from the current conversation. Run from the repository root; installation is optional:

```bash
python3 session-analytics/run.py prepare \
  --input-dir data/local/batch-summary-reextracted-20261025 \
  --output-dir data/local/session-analytics/baseline-20261025 \
  --model gpt-6.1-sol --reasoning high --expect-count 35

python3 session-analytics/run.py run \
  --input-dir data/local/batch-summary-reextracted-20261025 \
  --output-dir data/local/session-analytics/baseline-20261025 \
  --model gpt-6.1-sol --reasoning high --expect-count 35 --workers 2

python3 session-analytics/run.py validate \
  --output-dir data/local/session-analytics/baseline-20261025

python3 session-analytics/run.py report \
  --output-dir data/local/session-analytics/baseline-20261025

python3 -m unittest discover -s session-analytics/tests -v
```

`prepare` makes **zero model/network requests**. It writes `outgoing-preview.json` and one exact normalized packet per session under `outgoing-packets/`, including the requested model, provider, and reasoning setting. `run` sends all retained user/assistant text and selected tool-output excerpts to the selected OpenAI transport, then sends that same dialogue with extracted evidence to the assessment stage. This content may include private project, personal, or financial information. No attachment contents or original usage/configuration ledger are included as structured fields; message/tool text can itself mention those details. Both stages use the same explicitly selected model/reasoning settings, which participate in cache identities. No alternative model is selected automatically.

An optional `openai-responses` adapter is also implemented but was not used for this pilot. No credential setup is required to inspect or validate the completed results.

For the Codex provider, the adapter prefers the executable bundled with the macOS ChatGPT/Codex app when present, falling back to `codex` on the command search path. Set `FBN_CODEX_EXECUTABLE` to choose an explicit runtime. The resolved executable is recorded in evaluator metadata so runs identify the runtime they used.

The adapter uses ephemeral, read-only model jobs with shell, apps, plugins, browsing, hooks, memories, and agent delegation disabled. It supplies a replacement evaluator instruction file and validates structured output. It rejects unexpected tool activity. Normal Codex authentication/runtime access may require execution outside a restrictive file sandbox. It does not edit authentication or user configuration. Supported runtime flags are documented in [official non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode) and the [configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

Each session goes through two model stages: feedback evidence extraction, then full-dialogue assessment. Exact quote offsets are computed and verified in code, using Unicode code points. Unsupported outcome claims become unknown. Failed model requests remain processing failures, not unknown outcomes. A subsequent substantive result cannot silently inherit acceptance of an earlier version. Multiple-objective sessions require whole-session evidence for a whole-session outcome.

The default packet follows the conversation-only pilot: all retained user/assistant messages and zero tool excerpts. Opt in with `--tool-excerpts N` to include up to N selected historical tool-output excerpts of at most 2,400 characters each. Selection is based on check-related wording and is incomplete; omitted-event counts remain recorded. Coverage validation requires every conversation reference, permits additional known tool references, and rejects missing, unknown or duplicate references with specific diagnostics. It never manufactures a coverage declaration. Attachments are references only. Dialogue exceeding 120,000 characters fails explicitly; automatic chunking is not implemented. All 35 specified baseline snapshots fit that bound. Credential-shaped source dialogue is rejected rather than uploaded; matching tool outputs are omitted.

## Outputs

All private output files use mode `0600`, with directories `0700`. Input summaries remain unchanged. Output directories must be separate from the baseline and cannot contain it. A run lock prevents concurrent writers.

| Artifact | Purpose |
|---|---|
| `outgoing-preview.json`, `outgoing-packets/` | Exact local model-payload preview, produced without network requests |
| `baseline-availability.json` | Deterministic field inventory, without outcome inference |
| `reviewed-feedback.json`, `reviewed-feedback-summary.json`, `reviewed-feedback.csv` | Source-matched user reviews and aggregates by recorded work model/reasoning, separate from automatic labels |
| `analysis-<summary-id>.json` | Independent classification, outcome dimensions, validated quotes, events, scope, resources and provenance |
| `run-manifest.json` | Per-input state, baseline fingerprints, source preservation, evaluator identity and separate model usage |
| `indicators.json` | Counts, denominators, coverage, unknown reasons, and resource context |
| `configuration-activity.json`, `configuration-activity.csv` | 7/30/60-day model/effort work-turn and distinct-session counts, endpoint, counting rules and source coverage |
| `dashboard-sessions.json` | Separate `fbn-observatory-session-analytics-1` projection; no import into the existing dashboard |
| `gap-report.json` | Remaining evidence and integration gaps across all six conceptual views |
| `sessions.csv` | Flat session indicator rows; leading spreadsheet-formula characters in strings are escaped |
| `report.md`, `report.html` | Local reports; the HTML has expandable evidence, escapes source text, and loads no external resources |
| `calls/` | Private prompts, structured answers, immutable physical-call logs, and diagnostics |
| `stage-evidence/`, `validated-evidence/`, `stage-assessments/` | Separately saved intermediate judgments from the current-session conceptual pilot |
| `review-plan.json`, `pilot-review.md`, `two-stage-example.json` | Pilot source selection, interpretation notes and a concrete two-stage example |

Unchanged reruns reuse final records and stage results. Cache identities include source revision/content, normalized packet, prompts, fixed schemas, model/settings, and implementation fingerprints. Changed source content during a call defers publication. Same-revision identity conflicts are reported. Retries are bounded by `--attempts`; a failing session does not discard healthy sessions. Original work usage is copied once for context; evaluator usage is tracked separately and does not increase captured-work totals.

Acceptance, satisfaction, iteration, and technical success are independent. Default acceptance aggregates count explicit user statements identified automatically; contextual outcome inferences have distinct basis fields. Unknown outcomes remain in session-share denominators, and zero denominators are unavailable. All labels remain unreviewed. Quote validation does not measure semantic accuracy, and observed corrections do not establish manual repair time. This personal sample does not establish a community rating or causal model comparison.

## Ownership

`fbn_session_analytics/normalize.py` owns input preparation; `contracts.py` the fixed model schemas; `judge.py` the Codex transport; `openai_judge.py` the optional direct API transport; `configuration_activity.py` deterministic turn/configuration reconstruction and date-window counts; `reduce.py` evidence validation and outcome rules; `pipeline.py` batch/cache behavior; `report.py` independent artifacts; and `cli.py` commands. Prompts and tests belong to this package. There are no import or runtime dependencies on the existing skill, demo, or companion modules. The consumer boundary is the summary JSON format.

## Captured user feedback

The local companion snapshots matching `batch-review-result.json` answers into a separate `reviewed-feedback.json` beside the selected session inputs. Reviews join by summary identity, revision and exact source fingerprint; outdated or unmatched reviews stay excluded. Source summaries and original reviews remain unchanged, and human answers are not sent to the evaluator or used to overwrite automatic labels.

Reports include user-feedback coverage, willingness to use the result, positive/neutral/negative satisfaction and the 1–5 worked-score distribution, mean and median for each recorded work-model/reasoning combination. All selected summaries are counted, including sessions whose automatic assessment failed. A mixed-configuration session counts once for every distinct combination it contains, so group totals overlap; this is descriptive feedback, not causal model attribution. Missing answers are unavailable rather than negative or zero. Regenerating the report can refresh captured feedback without new model calls.
