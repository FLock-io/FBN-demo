// ## Glossary
// FBN: FLock Benchmark Network. Codex: the conversation host loading this entry.
// MCP: Model Context Protocol, carrying host-bound tool calls and native forms.
// Python backend: the existing canonical implementation behind this TypeScript entry.
// Standard input/output: private process streams forwarded without rewriting metadata.
import { runPythonMcp } from "../../scripts/harness/python-mcp.ts";

await runPythonMcp(import.meta.url, "fbn.session_analysis.codex_adapter");
