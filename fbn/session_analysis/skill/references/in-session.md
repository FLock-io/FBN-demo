# In-session feedback handoff

## Glossary

- In-session: invocation inside the source conversation being analysed.
- Cutoff: the instant before the invocation begins, expressed as an ISO 8601 timestamp such as `2026-01-01T12:00:00Z`.
- Standard input: the running process's input stream.
- JSON: structured text values. `null`: an explicitly unanswered value or skipped feedback.
- Preview: the validated restricted submission, excluding detailed conversation and narrative.

Resolve the parent session and freeze the cutoff before launching the workflow. Start the helper in a persistent terminal process with:

```bash
python3 "$FBN_SKILL_DIR/scripts/fbn_session_analysis.py" \
  --mode in-session --session-file /path/to/parent-session.jsonl \
  --cutoff-at PRE_INVOCATION_TIMESTAMP --feedback-stdin
```

Restricted submission saving is already enabled by default; use `--session-name LABEL` for an indicative local filename or `--no-save-submission` when the user opts out. Add `--save-private-archive` only when the user explicitly requests detailed saving. The command emits a restricted preview and one set of feedback questions, then waits in the same process. Present the preview and ask these together through the harness's user-input interface:

1. **Will I use this result?** Yes / No / unanswered.
2. **Was I happy with the work?** Positive / Neutral / Negative / unanswered.
3. **Did the result actually work?** 1–5 / unanswered; 1 = did not work, 5 = fully worked.

Explain that the answers refer to the original work. Wait for the user to answer or explicitly skip. Do not infer answers from the automatic assessment or a timeout. Do not repeat the questions when retrying stages or requested saves within this invocation.

Send a single JSON line to the existing process's standard input. Example of supplied answers:

```json
{"will_use":true,"happy_with_work":"neutral","worked_score":4}
```

Use `null` fields for unanswered individual questions and the JSON line `null` for explicit skip. End-of-input or process loss is not consent to skip and must leave requested submission publication unfinished. `--feedback-json` is available for explicit answers already supplied or controlled test doubles; never fabricate human ratings.

Do not end and restart the workflow merely to carry feedback through a file. The active process retains private evidence in memory; restarting requires recomputation unless the user separately requested a compatible private archive. The cutoff excludes the workflow questions, answers and worker activity from work counts and automatic evidence.
