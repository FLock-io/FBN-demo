---
name: fbn-session-analysis-opencode
description: Select an OpenCode Desktop session for FBN and route supported session inputs to the shared FBN workflow. Native OpenCode export analysis is pending.
---

# FBN Session Analysis from OpenCode Desktop

## Glossary

- FBN means FLock Benchmark Network.
- Source harness means the agent environment that produced the session.
- Evaluator means the configured model runner that summarises and assesses the session.
- Restricted submission means the validated FBN record prepared for review without the detailed transcript.

## Select the source

Use a session or export explicitly selected by the user. Ask for the session identity or export path if the selection is ambiguous. For work done in OpenCode Desktop, OpenCode is the source harness and Desktop is the client. The FBN evaluator is a separate setting.

For a native OpenCode session or export, explain that this checkout still needs the OpenCode reader before FBN can analyse it. Stop at source selection. Keep session identities, paths and transcript content out of shared output.

## Run FBN for a supported saved input

For a user-selected Codex session log or a detailed FBN session summary produced by a supported reader, follow the [canonical FBN skill](../../../fbn/session_analysis/skill/SKILL.md). Run the shared command from the FBN-demo worktree root:

```sh
python3 -m fbn session-analysis --mode batch --session-file "$FBN_SESSION_FILE" --harness codex
```

Set `FBN_SESSION_FILE` to the selected file path. The `--harness codex` flag selects the evaluator. Present the restricted submission and follow the canonical skill's local save and feedback rules.
