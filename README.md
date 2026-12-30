# k8s-mcp-sre

Production-grade **Kubernetes SRE Diagnostics MCP Server** built in Python with **FastMCP** (`fastmcp>=4.2.0`), featuring:

- **Visual ASCII / Unicode diagnostics**: `topology_map` (ownership tree + health badges) and `rollout_status_bar` (readiness bars).
- **Pre-correlated fault bundles**: `diagnose_pod` (container states, warning events, deduplicated + secret-redacted logs).
- **Safety-first mutations**: `safe_scale` defaults to server-side `dry_run`, enforces `K8S_MCP_READ_ONLY=true`, requires `confirm=True`, caps replica bounds, and optionally writes JSONL audit logs (`K8S_MCP_AUDIT_LOG`).
- **Dual transport**: `stdio` for VS Code / local harnesses and Streamable HTTP (`K8S_MCP_TRANSPORT=http`) for containerized / Helm deployments (including ServiceAccount, read-only ClusterRole, ClusterRoleBinding, Service, and Deployment).

## Quick Start (Local / Rancher Desktop)

1. Install `uv` (if not already installed) and sync dependencies:
   ```bash
   uv sync --dev
   ```
2. Run unit tests & lint:
   ```bash
   uv run ruff check src tests
   uv run pytest -v
   ```
3. Seed demo failure workloads (optional):
   ```bash
   bash scripts/seed_failures.sh mcp-demo
   ```

## Host in VS Code

- **Workspace-root Copilot config (`.mcp.json`)**: Uses the portable `mcpServers` format.
- **Editor-managed config (`.vscode/mcp.json`)**: Included for compatibility.
- Open Copilot / Agent chat, verify `k8s-mcp-sre` tools are enabled, and run:
  - `topology_map` on `mcp-demo`
  - `rollout_status_bar` on `mcp-demo`
  - `diagnose_pod` on `crash-demo` in `mcp-demo`
  - `safe_scale` with `mode="dry_run"`

## Cleanup

```bash
bash scripts/cleanup_failures.sh mcp-demo
```
