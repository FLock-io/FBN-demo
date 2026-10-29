# Local workflows

## Glossary

- Task / session: one user objective / a conversation that may contain several objectives.
- Companion: local usage collection and reviewed task feedback. Skill: reusable summary instructions and tools.
- CodexBar: the separate account-usage helper, used by the companion but not by standalone summaries.
- JSON / CSV: structured records / comma-separated table. Deeplink: a `codex://threads/<thread-id>` conversation reference.
- SQLite: the private local database format. Synthetic: fictional data used for demonstration.

## Companion

From the repository root, `python3 run.py` or `python3 -m fbn serve` starts the local application on `http://127.0.0.1:8775`. It imports seven days in the background, refreshes every 60 seconds, and resumes the same ignored `data/local/fbn.sqlite3`. `--help` lists settings; `--port 8777` changes the port. A one-shot import is `python3 -m fbn import --days 7`.

Use tab 02 to select dates, inspect sessions and enter optional feedback. Split a session at a later turn to separate objectives. Link a segment to an existing task to join work across conversations; unlink restores that segment's saved feedback. Follow-up labels remain distinct from correction counts. A failed source keeps its last-good snapshot without erasing feedback.

Tab 03 contains six dashboard views. `source=personal` uses actual saved enrichment; `source=enriched` uses saved fictional enrichment; default `source=demo` shows the complete concepts with page-only feedback. In tab 02, the corresponding datasets are `mode=actual` and `mode=synthetic`. Hosted usage offers fictional data only. Preview does not depend on captured records.

## Task and batch summaries

Use the [skill guide](../../skills/fbn-task-summary/README.md) for prepare, boundary review, save and exact-payload export. Its runtime is portable and does not start the companion, CodexBar or another model session. Detailed files stay private; explicit user feedback remains optional and unknown answers remain unknown.

Offline batch example:

```bash
python3 skills/fbn-task-summary/scripts/fbn_batch_summary.py \
  --input skills/fbn-task-summary/examples/threads.csv \
  --sessions-dir skills/fbn-task-summary/examples/batch-sessions \
  --output-dir data/local/batch-summary-example
```

The supplied fictional records create two summaries with 150 and 60 tokens; the latter retains its interrupted status. A rerun reports both unchanged. For personal work, select a private CSV/JSON link list and omit `--sessions-dir` to search locally saved and archived Codex records. Links do not download remote records. Active/incomplete history is deferred.

Task and whole-session summaries use separate checkpoints and scopes. Batch records may contain multiple tasks; no automatic segmentation or generative batch account is implemented. Their files do not currently import into the companion/dashboard. See [record limits](../../skills/fbn-task-summary/references/record-and-limits.md).
