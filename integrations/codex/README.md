# Codex FBN integration resources

## Glossary

- FBN: FLock Benchmark Network. Codex: the target conversation application.
- TypeScript entry point: the executable adapter registered with the host.
- MCP: Model Context Protocol, carrying local tools and structured feedback.

The maintained entry point is [`.codex/extensions/fbn-session-analysis.ts`](../../.codex/extensions/fbn-session-analysis.ts). Its [registration guide](../../.codex/README.md) and [unchanged hook definition](../../.codex/hooks.json) now live under `.codex/`, consistently with the harness-specific extension layout.

This directory retains controlled verification helpers only: `smoke.py`, `probe_metadata.py` and `review_hooks.py`. They register the TypeScript entry point in dedicated processes; they do not install into normal profiles or change security settings.
