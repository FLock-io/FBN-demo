// ## Glossary
// FBN: FLock Benchmark Network. MCP: Model Context Protocol, the host's tool interface.
// Entry point: this TypeScript process, registered as OpenCode's local FBN server.
// Python backend: the existing source-bound controller and canonical analysis workflow.
import { runPythonMcp } from "../../scripts/harness/python-mcp.ts";

runPythonMcp(import.meta.url, "fbn.session_analysis.opencode_mcp");
