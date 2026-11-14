---
name: fbn-session-analysis-dsh
description: Run FBN session summary and analysis for a session from DeepSeek Harness Desktop.
---

# FBN Session Analysis from DeepSeek Harness Desktop

## Glossary

- FBN means FLock Benchmark Network.
- DSH means DeepSeek Harness Desktop, the application that records the conversation.
- Session log means the structured record in the ZIP archive downloaded by DSH.
- Restricted report means the local FBN result with analysis, usage and optional feedback.

## Select the session

For the current conversation, use the local FBN integration when available. Otherwise, use DSH's **Download session log** action or `/export` in the intended conversation and select that archive explicitly. References to other sessions in the conversation do not select those sessions.

Use the canonical session-analysis workflow in the configured FBN checkout. Resolve the checkout independently of the current DSH project directory. Follow its local save and validation settings.
