# Architecture: `k8s-mcp-sre`

`k8s-mcp-sre` is a local-first Model Context Protocol (MCP) server built on Python 3.13 and MCP SDK 2.x (`MCPServer`) that exposes read-only Kubernetes diagnostics, rollout controls, and policy-gated CRUD operations to AI clients (such as Copilot CLI or VS Code) without granting raw `kubectl` access.

## 1. High-Level Request & Policy Flow

```text
MCP Client (Copilot CLI / VS Code)
  │  stdio (JSON-RPC 2.0)
  ▼
src/k8s_mcp_sre/server.py (MCPServer, 14 tools)
  ├──► policy.py (enforce_namespace, authorize_mutation, authorize_crud)
  │      ├── Blocked -> audit.jsonl (outcome="blocked") -> return {"status":"blocked",...}
  │      └── Allowed
  │            ├──► diagnostics.py / triage_ops.py / rollout_ops.py / crud_ops.py
  │            │      ├── Read: CoreV1 / AppsV1 / BatchV1 / NetworkingV1 queries + log redaction
  │            │      └── Mutate: dry_run="All" preflight -> optional apply (confirm=True)
  │            ▼
  │      audit.jsonl (ts, context, tool, namespace, target, mode, read_only, outcome, detail)
  └──► ToolError (isError=true) on unhandled exceptions (audited with outcome="error")