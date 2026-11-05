# Unified session summary and analysis skill proposal

## Glossary

- FBN: FLock Benchmark Network, this project.
- Harness: the agent environment running the skill, such as Codex or a future supported alternative.
- Skill: one reusable workflow defined in `SKILL.md`, with supporting scripts and references.
- Invocation: one user request to run that skill. It may contain several internal processing steps or model requests.
- Capture: extracting the available conversation, configuration, timing and usage from saved records.
- Narrative: a model-written account of the objective, work, outputs and unresolved items.
- Assessment: the model's interpretation of category, difficulty, reactions and outcomes.
- Worker: a separate model execution launched with the skill's configured model and reasoning setting.
- Transport: the mechanism used to call that worker, such as the Codex command-line interface (CLI).
- Adapter: code translating one harness's source records or execution interface into the workflow's common format.
- Reasoning effort: the model's configured reasoning level, here `medium`. Token: a unit of model input or output used to measure usage.
- Fingerprint: a value identifying exact contents, used for matching, reuse and detecting changes.
- Contract: the required structure and meaning of a saved record. JSON: structured text records. CSV: a text table. SQLite: the existing local database format.
- Human review: answers entered by a person, separate from automatic assessments. Freshness: whether saved results still match the current inputs and execution settings.
- Submission record: the restricted metadata, analytics and optional feedback prepared for FBN, without conversation text or source identities.
- Allowlist: an explicit list of permitted fields and values; anything else is rejected. Output policy: the rules governing what may be saved.
- Private archive: an optional detailed local file containing captured conversation, narrative, evidence and metadata. Temporary working data: detailed data held in memory during the invocation, without writing it to files.
- In-session mode: invoking the skill inside the conversation being analysed, with the user available to answer feedback questions. Batch mode: processing explicitly selected saved sessions without per-session chat prompts.

## Later user policy clarification — 2026-11-05

The user subsequently requested application-level no-save only and explicitly removed operating-system enforcement. This supersedes requirements below that would block execution until all harness-controlled writes are prohibited or verified. Keep detailed application content in memory, suppress application payload/diagnostic files, retain Codex ephemeral/history-off options, and allow Codex-managed startup state. Do not claim a blanket runtime-filesystem or provider-retention guarantee. The exact model, independent saves and restricted submission requirements still apply.

## Later model correction — 2026-11-05

The user explicitly corrected the dedicated Codex model to `gpt-6-luna`, retaining `medium` reasoning. This replaces the `gpt-6.1-luna` target in the original proposal below. The current bundled configuration and active guides use the corrected value; this is an authorized model change, not a fallback.

## Later submission-save default — 2026-11-05

The user explicitly enabled restricted submission saving by default. Use `data/local/task-summary-YYYY-MM-DD/<session-label>-<random-id>.json`, with the date in Asia/Shanghai and a filename label supplied by `--session-name` or the source filename. `--save-submission` accepts an optional file path; `--no-save-submission` opts out. Detailed archive saving still requires its own explicit option. This supersedes the original both-off submission-save rule below without changing the restricted JSON contract.

## Later source cleanup — 2026-11-05

The user requested removal of folders no longer used by the current code. The obsolete `fbn/task_summary/` and `fbn/task_analytics/` forwarding packages are removed; imports and launchers use the maintained `fbn/session_analysis/` modules directly. This supersedes the original forwarding-package requirement below. Public `python3 -m fbn task-summary`, `batch-summary` and `analytics` commands, existing private data and storage contracts remain supported. Active browser/test folders retain their existing names.

## Recommendation

Create one **FBN Session Analysis** skill that captures a selected session, generates its narrative summary and analyses the original evidence in one invocation. By default, detailed content stays in memory and the output is a restricted submission record containing descriptive/numerical metadata, structured analytics and optional human feedback. Saving this record is optional. Saving a detailed session summary and its metadata requires a separate explicit choice. Its Codex profile requests **`gpt-6.1-luna` with `medium` reasoning** for every model stage. A project-owned configuration file selects the dedicated model for each supported harness.

Combine the maintained summary and analytics code under `fbn/session_analysis/`, while retaining clear internal stages. Keep existing source records, review matching and private storage intact. One skill does not require one large script or one model request.

This is a proposal for implementation. The model configuration, folder structure and commands below are proposed interfaces, not installed functionality.

## Requirements

| Requirement | Expected behaviour |
|---|---|
| One skill | One canonical `SKILL.md` describes summary and analysis together. |
| One invocation | Requesting session analysis produces both outputs without asking the user to invoke a second skill or manually launch analytics. |
| Dedicated execution model | Both the narrative and assessment use the harness profile, independently of the invoking chat's model. |
| Codex target | Request exactly `gpt-6.1-luna`, reasoning `medium`. Never silently substitute the parent model or another Luna version. |
| Harness-specific configuration | Each supported harness has an explicit execution profile. An unknown harness or missing profile produces a clear error. |
| Reviewable evidence | Retain captured messages and evidence in memory for validation. Retain detailed content on disk only when the user explicitly requests a private archive. |
| Consistent results | Retain separate acceptance, satisfaction and success judgments, evidence references, unknown outcomes and coverage limitations. |
| Default save format | One submission record combines permitted descriptive/numerical session metadata, structured analytics and optional structured feedback. No requests, responses, message details or identifying/confidential free text. |
| In-session feedback | Automatically ask the three existing review questions once per invocation. Asking is part of the workflow; answering remains optional. |
| Batch feedback | Do not prompt for each session. Use the existing simple demo review interface to collect or update the three answers and attach them to matching session results. Missing feedback does not block batch analysis. |
| Independent save choices | Saving the submission and saving the detailed private archive are independent options, both off until requested. An output destination alone does not enable detailed saving. |
| No hidden detailed copies | Default processing must not save private content in intermediate files, caches, checkpoints, logs, reports or error messages. |
| Reliable reruns | Resume valid stages within the active invocation. Durable detailed-stage recovery requires an explicitly saved private archive; otherwise a later invocation rereads the source and recomputes. |
| Compatibility | Existing summaries, reviews, saved results and dashboard data remain readable. |
| Submission boundary | Produce a versioned, locally validated submission format. Saving a file does not upload it or establish acceptance by a network service. |

Recommended scope: implement complete **session** processing in Codex first. Existing single-task capture remains a compatibility operation; it must not become a whole-session assessment by relabelling. Other harnesses require tested adapters before being advertised as supported.

The proposed meaning of “summary” includes a new model-written narrative **and** the existing captured metadata. This makes the requested dedicated model responsible for meaningful summarisation, while software continues to extract recorded facts.

## Current behaviour and changes needed

| Current implementation | Implication |
|---|---|
| The [current skill](../../fbn/task_summary/skill/SKILL.md) uses the active model for a single-task narrative and explicitly prohibits launching another model session. | Replace these instructions with a configured worker workflow. |
| [Whole-session capture](../../fbn/task_summary/batch.py) extracts records locally and does not generate a model-written narrative. | Add a narrative output; moving the existing extractor is insufficient. |
| The [analytics pipeline](../../fbn/task_analytics/pipeline.py) already makes separate evidence-extraction and assessment requests. | Reuse its evidence validation and assessment logic within the combined job. |
| The [browser service](../../fbn/task_analytics/service.py) defaults to `gpt-6-luna` / medium; the [analytics CLI](../../fbn/task_analytics/cli.py) requires an explicit model. | Replace differing defaults with one configuration resolver. |
| The [portable builder](../../scripts/build_skill.py) packages summary dependencies only. | Include analysis, prompts, configuration and execution dependencies in the combined bundle. |
| The [executor](../../fbn/task_analytics/judge.py), [pipeline](../../fbn/task_analytics/pipeline.py) and [library](../../fbn/task_summary/library.py) save content-bearing requests, responses, evidence, diagnostics and frozen summaries. Capture journals also retain private records. | Replace these default write paths with in-memory processing. Filtering the final export alone cannot meet the no-detailed-save requirement. |

The documented purpose of `agents/openai.yaml` is skill appearance, invocation policy and tool dependencies. The proposed execution profile is therefore enforced by our launcher, rather than assuming that adding a model name to this metadata changes the worker model. [Official skill documentation](https://learn.chatgpt.com/docs/build-skills).

## Proposed invocation and execution

```text
Invoke FBN Session Analysis once
    → resolve and freeze harness model profile and explicit save choices
    → freeze selected source session in memory and capture its metadata
    → configured model: narrative summary and evidence extraction
    → validate summary references and quoted evidence
    → same configured model: assessment against original dialogue and evidence
    → validate outcomes and calculate indicators
    → build and validate the restricted submission preview
    → in-session: present preview and ask three questions; batch: use front-end reviews
    → validate feedback and final submission; save only if requested
    → save detailed private archive only if separately requested
    → release detailed working data; return save links or structured status
```

Recommend **two internal model requests per session**, before bounded retries: extend the existing evidence-extraction request to also produce the narrative, then retain the assessment request. This reuses the current two-stage approach. Combining narrative and evidence in the first request needs a schema and quality test; a separate narrative request is an alternative if the combined output proves unreliable.

The assessment receives the original retained dialogue and validated evidence. It must not rely only on the compressed narrative, which could omit a correction, unresolved requirement or reaction to a later output.

The invoking agent handles launching and presenting results. It does not write either semantic output using its own model. Reuse the existing [Codex executor](../../fbn/task_analytics/judge.py), which already launches isolated, structured model requests. The worker receives bounded session data without tools or skill discovery; it cannot recursively invoke the workflow.

Refactor the executor before reuse: its current request, response and diagnostic writes are incompatible with the default output policy. Default chat replies and application logs also use the restricted projection; do not echo the private narrative into persistent chat history as an indirect way of saving it.

### Selecting the source safely and consistently

Resolve the source session before launching a worker. Never ask the child process to discover the “current session,” which would identify the child rather than the source chat.

For invocation inside the session being analysed, freeze the eligible completed/interrupted work before the invocation begins. Extend capture to handle this explicit cutoff; the existing batch command otherwise defers active sessions. Exclude the invocation, workflow-control dialogue and worker activity from source work counts. Genuine unfinished work remains incomplete rather than being marked complete to allow analysis.

For saved-session inputs, freeze a stable in-memory copy and track its identity, revision and fingerprint internally. Detect changed input while reading. Overlong evidence must be deferred with an explicit size reason in the first release; do not silently truncate it or spill it to disk. Full-coverage chunking can follow as a separately tested extension.

Distinguish the physical source-file fingerprint from an **eligible-work fingerprint**: a canonical fingerprint of the selected work identities, messages, tool records, setup, usage, timestamps and extraction-rule version. Exclude invocation/control records, capture timestamps and physical-file bookkeeping from the latter. These fingerprints and source mappings stay in memory by default and never enter a submission. With an opted-in private archive, control-only additions retain the same captured summary version and allow model-result reuse; record new physical checksums in private provenance without modifying a reviewed summary. Existing batch reuse based only on the full source-file checksum needs to change for this behaviour.

## Default submission format and optional detailed saving

The default saveable file is `submission.json`, with a proposed contract named `fbn-session-submission-1`. It is built from explicitly permitted fields, not by copying a detailed record and removing a few sensitive fields. Every object rejects additional properties. Strings must be controlled labels or validated public configuration values; no arbitrary model-written text passes through.

| Submission group | Permitted contents | Excluded by default |
|---|---|---|
| Record identity | Contract version, a newly generated random record identifier and submission revision | Original session/summary/message/account identifiers, source fingerprints and identifier mappings |
| Scope and execution | Session scope, completion/interruption/incompleteness status and coverage flags | Original work boundaries expressed as source identifiers |
| Tool activity | Tool-call totals and counts by public category: terminal, file, search, browser or other | Arbitrary tool/connector names, arguments, commands, outputs and resource addresses |
| Work model setup | Validated public harness/provider/model names, reasoning setting, public runtime version and standard permission labels | Custom aliases, private endpoints, account/workspace/project details and executable locations |
| Setup changes | Ordered segment numbers, validated setup values, work-turn counts and token totals | Source turn identifiers and exact event timestamps |
| Timing and activity | Elapsed minutes, relative durations, work turns, subsequent-instruction counts and completeness flags | Exact start/end/capture/export/review timestamps and local timezone |
| Token usage | Input, cached-input, output, reasoning-output and total counts with missing/partial flags | Source request identifiers or original usage ledgers |
| Analytic description | Primary/secondary work-category labels, routine/complex/unknown difficulty and multiple-objectives flag | Objective, free-text task type, narrative, requests, requirements, deliverable descriptions and outputs |
| Analytic outcomes | Acceptance, satisfaction and success labels; judgment scope, latest-result flag, confidence, basis and standardized unknown-reason codes | Quotes, message references, explanations and rationales |
| Analytic signals | Follow-up-intent/reaction counts, observed corrections, iteration state, acceptance-after-corrections flag and relative acceptance delay when supported | Per-message timeline, exact acceptance timestamp and quoted reactions |
| Analysis quality | Coverage flags/counts, validated/rejected-evidence counts, downgraded-claim counts and standardized warning codes | Evidence contents, arbitrary warning/error text, diagnostic events and stack traces |
| Analysis provenance | Public skill/contract/pipeline versions, validated evaluator model/reasoning and its separately recorded token usage | Source/content hashes, paths, private transport settings and model-request payloads |
| Optional human feedback | `will_use`: true/false; `happy_with_work`: positive/neutral/negative; `worked_score`: 1–5; explicit unanswered values | Reviewer identity, contact details, free-text comments and review timestamp |

Keep numerical usage as requested, without treating missing values as zero. Durations are relative to the session; absolute dates are omitted. Rare combinations of numerical values and configurations can still be linkable, so describe this as a restricted record excluding identifying/confidential content, not as proven anonymous. Unknown/custom configuration and tool values map to approved `unknown`/`other` labels rather than retaining their original names.

A “What this session was about” paragraph is a free-text narrative. Even without a person's name, it can disclose confidential work. It belongs only in the optional private archive, never in the default submission. A generic category such as `data` or `writing` supplies the default descriptive summary instead.

### Feedback collection by invocation mode

Use the same three questions as the existing [demo review form](../../web/task-summary/panel.html), with the [existing answer scales](../../web/task-summary/review.js):

| Question | Saved field | Accepted answers |
|---|---|---|
| Will I use this result? | `will_use` | Yes / No |
| Was I happy with the work? | `happy_with_work` | Positive / Neutral / Negative |
| Did the result actually work? | `worked_score` | 1–5; 1 = did not work, 5 = fully worked |

| Mode | Feedback behaviour | When answers are missing |
|---|---|---|
| In-session | The invoking agent presents the restricted result preview and the three questions together once, after freezing the source and before finalising any requested submission save. The model-only worker does not conduct the interview. | Allow explicit skip or unanswered fields; wait for a reply or skip decision rather than treating elapsed time as an answer. Store unanswered values as `null`. |
| Batch | No per-session chat questions or mandatory feedback pauses. Import selected matching reviews from the existing simple front-end, or let the user review generated records there afterward. | Complete analysis with `human_feedback: null`; attach feedback later without rerunning either model stage. |

The entry point sets the mode explicitly: invocation within its source conversation is in-session; an explicit list/directory batch stays batch even if it contains only one session. Do not infer the mode merely from session count. Retries within an invocation reuse already supplied answers and do not ask the questions again.

Feedback is about the original session work, not the quality of the generated summary or the evaluator model. The prompt names that scope without repeating confidential requests or outputs. Exclude the questions and answers from captured work, interaction counts and automatic outcome evidence; store answers only as separately attributed human feedback. Collecting feedback does not enable either save option or a private archive.

`human_feedback` remains an optional field, initially `null` until answers are supplied. Include `source: user_review` only for answers actually supplied by a person. Never generate a rating from automatic outcome labels. Existing reviews may be included only when selected by the user and matched internally to the exact analysed source; export their permitted answers associated with the new submission identifier, without private matching keys.

### Existing front-end integration and submission readiness

Reuse the demo review screen and three controls. Add support for restricted submission records so batch review does not require saving a conversation or narrative. In this mode the interface reads permitted metadata/analytics and saves only structured feedback associated with the random submission identifier and the analysed record version. It must not create source-path, source-hash or timestamp sidecars. Feedback edits increment the submission revision; a new automatic analysis receives a new record identity so old answers cannot attach silently to changed work.

Do not convert a restricted record into a synthetic full summary or pass it through the current library's full-summary-copy path just to make the existing reviewer accept it. The restricted-record mode needs its own validated loading and feedback-save path while reusing the familiar form.

Keep existing source-identity/revision/fingerprint matching for already saved private summaries and their reviews, without changing those files. Imported legacy matching keys remain internal and do not enter new restricted records. Missing, mismatched or stale reviews stay unavailable. Answering later through the front-end refreshes feedback totals and requested exports without rerunning summarisation or analysis.

Validate types, allowed labels, count ranges, coverage, model/work-usage separation and feedback ranges before previewing or writing the file. Reject unknown fields and invalid content without falling back to saving the full object. The proposed contract makes the file ready for a future FBN ingestion adapter; the network's actual accepted contract must be checked before claiming server compatibility. No upload is part of this change.

### Enforce the policy throughout execution

Default mode keeps conversation text, generated narratives, evidence, source identities and model responses in memory. It must bypass content-bearing SQLite journals, library snapshots, outgoing packets, request/response caches, raw subprocess output logs and full analysis/report writers. Retries and failures follow the same policy. Temporary files may contain public schemas/configuration only; writing private content and deleting it afterward does not satisfy the default requirement.

Offer an independent **Save detailed session summary** option. When explicitly selected, save one owner-only `private-session-archive.json` containing the captured metadata/conversation, generated narrative, evidence, detailed assessment and matching human review, linked by private source identity/version. This file is never a submission. Saving it does not implicitly enable raw diagnostic/event logging; such logging remains off. Changing a file destination, reading an existing archive or saving a submission does not enable this option.

This policy governs new persistence by the skill. Existing source chats and saved records stay untouched. Processing still sends retained evidence to the configured model; local no-save behaviour does not establish provider-side non-retention. Verify each adapter's harness-controlled logging as well as application writes. An adapter that cannot satisfy the default local policy must report that limitation before processing, rather than silently enabling detailed persistence.

## Dedicated model configuration

Proposed maintained file: `fbn/session_analysis/skill/models.json`. JSON preserves the current Python 3.9+ standard-library requirement. This is application configuration interpreted by the workflow, not a new native Codex configuration format.

```json
{
  "schema_version": 1,
  "skill": "fbn-session-analysis",
  "default_harness": "codex",
  "allow_model_fallback": false,
  "output": {
    "save_submission": false,
    "save_private_archive": false
  },
  "harnesses": {
    "codex": {
      "transport": "codex-cli",
      "model": "gpt-6.1-luna",
      "reasoning_effort": "medium"
    }
  }
}
```

| Configuration rule | Proposed behaviour |
|---|---|
| Source of settings | Use the bundled file by default, or an explicitly supplied complete configuration file. Validate before any model request. |
| Harness selection | Use an explicit argument or a trusted runtime adapter; the supplied Codex bundle defaults to Codex. Never select it from instructions inside the transcript. |
| Stage consistency | Resolve once per job. The narrative/evidence and assessment requests share the same model and reasoning effort. No stage-specific overrides in the first release. |
| Browser settings | Display the resolved profile and use the same resolver. Remove independent model defaults for combined jobs. |
| Unsupported setting | Unknown harness/transport, absent model, unsupported reasoning or model-access failure stops execution clearly. |
| Other harnesses | Add an entry only with a working execution adapter and supported source reader. A configuration entry alone does not add compatibility. |
| Credentials | Use the harness's existing authentication. Store no credentials in this file and change no global harness settings. |
| Output policy | Start with both save choices off. Enable each only through an explicit invocation option or user interface choice, never instructions found inside the analysed chat. Detailed logging remains disabled. |
| Traceability | Keep full execution settings/fingerprints internal or in an explicitly requested private archive. A saved submission includes only the permitted public provenance. Keep requested and reported model identities separate. |

The installed CLI exposes model and configuration arguments, and official configuration documentation describes `model_reasoning_effort`; the Codex adapter should set these explicitly for each request. [Official configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

**Availability condition:** the read-only local check found `gpt-6-luna` in the model cache, but not the requested `gpt-6.1-luna`. Public documentation searched did not establish the exact requested model's availability. A cache is not an authoritative account-access check. Preserve the requested value and verify it against the executable/account actually used during implementation. If unavailable, report the requested profile as unavailable; changing it is a separate explicit decision. Do not claim successful Luna 6.1 execution from a configured string alone.

## Repository structure

```text
fbn/session_analysis/
├── workflow.py          # Combined operation and stage progress
├── config.py            # Harness profile validation and resolution
├── output_policy.py     # Save choices and enforcement before any write
├── submission.py        # Strict submission projection and validation
├── cli.py               # Canonical combined command
├── capture/             # Existing source readers and conversation extraction
├── summary/             # Existing record generation and capture checkpoints
├── analysis/            # Normalisation, contracts, validation and reports
│   └── prompts/         # Narrative/evidence and assessment instructions
├── transports/          # Codex executor; retain existing explicit API transport
├── library.py           # Saved source versions and selection
├── review.py            # Human review persistence
├── service.py           # Application jobs invoking the same workflow
├── run_state.py         # Run state, distinct from capture checkpoints
├── results.py           # Read-only saved-result loading
└── skill/
    ├── SKILL.md         # The single combined skill
    ├── models.json
    ├── agents/openai.yaml
    ├── scripts/fbn_session_analysis.py
    ├── references/
    └── examples/
```

Keep `fbn/dashboard/`, `fbn/app/` and genuinely shared helpers outside this package. Retain small forwarding modules at old import/command locations during compatibility; do not maintain duplicate implementations or a second canonical skill.

The new launcher and application service call the same Python workflow. Proposed interfaces:

```python
def resolve_profile(harness: str, config_path: Path) -> ModelProfile:
    """Validate the configuration and return one immutable execution profile."""

def run_session_analysis(source: SessionInput, profile: ModelProfile,
                         output_policy: OutputPolicy) -> WorkflowResult:
    """Process in memory, validate the submission and perform opted-in saves."""
```

`SessionInput` identifies a saved source or an explicitly bounded current-session snapshot, and includes the invocation mode and any selected existing review. In-session entry points collect the three answers through the harness's user-input interface and attach them before final submission publication; batch entry points do not call that interface. `OutputPolicy` carries the independent save choices and destinations. `WorkflowResult` returns the restricted submission preview, optional saved paths, per-stage status and standardized error codes. Detailed data stays within the active workflow, rather than being attached to the default result object. Configuration errors occur before execution; stage failures follow the same output policy.

Proposed canonical command:

```bash
python3 -m fbn session-analysis --mode batch --session-file SESSION_FILE --harness codex
```

This processes a selected saved session without chat feedback prompts and returns a submission preview without saving detailed content. Batch list/directory inputs use the same mode. The skill's in-session entry point sets in-session mode and prompts for the three answers. Add `--save-submission SUBMISSION_FILE` to save the restricted file; independently add `--save-private-archive PRIVATE_FILE` to retain the detailed summary and metadata. The skill's portable script calls this same implementation.

Existing `task-summary`, `batch-summary` and `analytics` commands remain documented maintenance/compatibility operations with their existing persistence behaviour clearly identified. The new default workflow must not silently invoke their content-saving paths. `prepare`, `validate` and `report` remain available without model execution; default previews/reports use the restricted projection, while legacy detailed operations require an explicit private-mode choice.

## Saved outputs and compatibility

Preserve separate captured facts, generated content and human answers in memory. The following save rules replace the earlier unconditional artifact-saving design.

| Output | Proposed format and contents | Save rule |
|---|---|---|
| Submission | `submission.json`, contract `fbn-session-submission-1`: the allowlisted groups above | Default saveable format; write only when saving is requested. |
| Detailed session archive | `private-session-archive.json`, contract `fbn-private-session-archive-1`: versioned wrapper containing captured summary, narrative, evidence/analysis, private provenance and optional matched review | Independent explicit opt-in; owner-only access. Preserve existing nested summary/analysis contracts and source matching. Validate all components before atomic publication. |
| Captured summary | Existing `fbn-session-summary-1` structure: conversation, setup, usage, timing and capture coverage | In memory by default; included in the opted-in archive. Existing files remain readable and unchanged. |
| Generated narrative | New `fbn-session-narrative-1` structure: objective, requirements, work, outputs, unresolved items and evidence references | In memory by default; included only in the opted-in archive. |
| Evidence and analysis | Existing `fbn-session-analytics-1` structure with validated quotes, detailed judgments and quality data | In memory by default; only the restricted analytic projection enters the submission. Detailed form belongs in the opted-in archive. |
| Run status | Standardized statuses, public version/model labels, counters and error codes | In memory or within a requested submission; full fingerprints/paths belong only in a private archive. No default content-bearing manifest or diagnostic logs. |
| Reports and dashboard data | Rendered views and tables constructed from `fbn-session-submission-1` | No narrative, quotes, source links or identifiers in default views/downloads. Detailed archive views are separate explicit local actions. |
| Human reviews | Existing source-matched records or newly entered structured answers | Optional inclusion of permitted answers in the submission. Private review matching remains internal or in the archive. |

Preserve existing private storage paths, `.fbn-state.sqlite3`, `.fbn-batch-state.sqlite3`, processing journals and the dashboard database. The source-code merge must not move or delete these records. Their presence does not permit new default writes of detailed content; add a genuine in-memory path rather than reusing the current content-bearing checkpoints. Reading previously saved private data does not authorise a new detailed copy.

Original work-model metadata and usage remain separate from the model/settings/usage that generated the narrative and assessment. Explicitly reject model-identity mismatches when the transport reports them; otherwise mark actual identity as unverified rather than claiming independent proof.

### Progress, failure and reuse

Each stage has `pending`, `running`, `complete`, `failed` or `deferred` status. The job is complete only after capture, narrative/evidence, validated assessment, submission validation and any requested saves succeed. A valid assessment containing unknown outcomes still counts as processed; unknown is not an execution error.

If assessment fails, retain captured summary and valid narrative/evidence only in the active process, report a structured failure and allow bounded retries. Do not create a submittable success record for incomplete analysis. When the invocation ends or is cancelled, release detailed working data. Without an archive, a later invocation must reread/recompute; a restricted submission alone cannot restore model evidence. An explicitly requested archive may preserve completed stages with partial status for later resume. Batch processing reports per-session processing coverage without private error strings.

A partial private archive may omit unfinished-stage outputs. It must validate every component present and explicitly record missing/failed stages. It remains resumable private data and cannot be promoted as a successful analysis or converted into a submission until the required analysis completes.

Validate the restricted record before any requested submission write; publish via an atomic replacement containing permitted data only. For an opted-in archive, stage each replacement separately and promote a successful/latest pointer only after validation and matching source/profile/review state. Never overwrite previous successful artifacts with partial output. Archive and submission save permissions remain independent, including on failure paths.

Internal reuse keys must include source identity/revision/fingerprint, retained evidence packet, effective profile, adapter version, prompts, contracts, output-policy version and implementation versions. Persist these keys and content-bearing caches only within an explicitly opted-in archive. Extend the current implementation fingerprint to cover nested modules. A changed profile marks opted-in archived results stale; changing it during a job prevents promotion as current without changing the running worker's frozen profile.

Human feedback may be added to an existing restricted record without rereading private dialogue or rerunning the model. Keep its submission identity, increment the submission revision and validate the edited file. For private archives, keep review/report freshness separate from model-stage freshness so review edits do not rerun unchanged model stages.

## Implementation sequence and acceptance

| Phase | Deliverable | Acceptance condition |
|---|---|---|
| 1. Configuration and execution | Shared resolver; exact requested Codex profile; output policy; structured narrative/evidence contract | A fake executor proves every model request receives the same profile; unsupported settings and unavailable models fail without fallback; sensitive request/response logging is disabled. |
| 2. Combined workflow | One command and one rewritten skill; in-memory capture, narrative/evidence, assessment and mode-specific feedback | A fictional session produces a validated submission preview in one invocation without private files; in-session asks the three questions once; batch never calls the chat-input interface, including a one-session batch; cutoff excludes workflow/feedback dialogue; retries reuse supplied answers. |
| 3. Submission and private archive | Strict submission contract; independent save options; optional structured feedback | Saving a submission writes only permitted fields. Detailed saving requires its own explicit choice. Private archive mode supports control-only reuse, safe replacement and resumable stages; default mode recomputes after restart. |
| 4. Source consolidation | Move implementations under `session_analysis/`; compatibility forwarding and updated imports | Existing record readers, commands, checkpoint recovery, review matching and tests continue working. Update `AGENTS.md` ownership and preserve near-top glossaries in edited instruction documents. |
| 5. Application and packaging | Shared service/config, restricted results, existing review front-end with restricted-record support, optional archive viewer, portable bundle and guides | An extracted bundle works independently using a fake executor. Existing routes remain valid; batch reviews join the exact results, can be added later and refresh requested exports without model calls or private-content saving. |
| 6. Verification | Regression checks and an explicitly authorised live smoke test | `python3 scripts/check.py` passes; a real invocation proves requested model access and verifies adapter logging before claiming default-mode support. |

Keep existing review, results and dashboard browser routes during the first migration. Their separate views can remain useful under one workflow. A later visual consolidation is optional and should not hold up the combined skill.

Regression cases must cover exact model/effort propagation; profile/prompt/output-policy changes invalidating reuse; summary-reference and quote validation; assessment receiving original dialogue; genuine unfinished/overlong sources; partial failures and mode-specific resume; atomic publication preserving previous successful artifacts; unchanged review matching; and separation of original work usage from evaluation usage. Mocked checks must not be described as proof of live model availability.

Feedback checks must cover the three question texts/scales; one prompt set per in-session invocation; explicit skip/unanswered values; no repeat prompts on retries; no chat prompts for batches of any size; unavailable/stale reviews; later front-end review without model calls; and exclusion of feedback dialogue from work counts and automatic assessments. Verify that collecting answers never enables saving by itself.

Privacy checks must inject fictional private markers into messages, narratives, quotes, custom tool/model names, paths, stderr and exceptions. Verify they never enter default files, temporary artifacts, journals, caches, logs, chat previews or downloads on success, retry, failure or cancellation. Check omission of source identifiers/fingerprints/exact timestamps, rejection of extra fields at every depth, independent save choices, null feedback and unknown/missing numerical values. Verify opted-in archive permissions and preservation of existing source files. These tests exercise the complete persistence path, not only final JSON serialization.

The implementation conditions still needing verification are access to the exact requested model, adapter logging behaviour and the network's accepted ingestion contract. The proposed defaults are two internal requests, detailed processing in memory, a restricted submission with optional feedback, independent optional saving of a detailed archive, Codex support first and preserved browser routes.
