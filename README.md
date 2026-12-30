# k8s-mcp-sre

A **Kubernetes SRE Diagnostics MCP Server** built with Python and FastMCP, exposing Kubernetes diagnostics and controlled operational actions to MCP-compatible AI clients.

[![CI](https://github.com/sanjay14073/k8s-mcp-sre/actions/workflows/ci.yml/badge.svg)](https://github.com/sanjay14073/k8s-mcp-sre/actions/workflows/ci.yml)

## Features

### Kubernetes Diagnostics
- **Topology Map:** Visualize workload ownership and health status.
- **Rollout Status:** Inspect deployment rollout progress and readiness.
- **Pod Diagnosis:** Investigate container states, warning events and logs.
- **Log Redaction:** Deduplicate and redact sensitive information from diagnostic logs.
- **Service Endpoints:** Inspect service endpoint availability.
- **PVC Health:** Check persistent volume claim status.
- **Node Pressure:** Inspect node resource pressure conditions.
- **Rollout History:** Review previous rollout revisions.

### Controlled Operations
- **Safe Scaling:** Scale workloads with configurable replica limits.
- **Safe Restart:** Trigger controlled rolling restarts.
- **Resource Operations:** Perform supported Kubernetes resource CRUD operations.

### Safety and Governance
- Read-only mode enabled by default.
- Namespace allowlist to restrict access.
- Dry-run support before applying changes.
- Explicit confirmation for mutations.
- Replica limits for scaling operations.
- Delete protection.
- Optional JSONL audit logging.

## Architecture

```text
             MCP Client
          (VS Code / Copilot)
                  |
                  | MCP
                  v
          +---------------+
          |  FastMCP      |
          |  Server       |
          +---------------+
                  |
          +-------+-------+
          |               |
          v               v
     Diagnostics     Controlled
       Tools          Operations
          |               |
          +-------+-------+
                  |
                  v
          Kubernetes Python
               Client
                  |
                  v
            Kubernetes API
```

The server supports local development through `stdio` and is configured for Streamable HTTP deployments.

## Technology Stack

| Component | Technology |
|---|---|
| Language | Python |
| MCP Framework | FastMCP |
| Kubernetes Integration | Kubernetes Python Client |
| Validation | Pydantic |
| Testing | Pytest |
| Linting | Ruff |
| Containerization | Docker |
| Kubernetes Packaging | Helm |
| CI | GitHub Actions |

## Prerequisites

- Python 3.13 recommended
- [uv](https://docs.astral.sh/uv/)
- Access to a Kubernetes cluster
- `kubectl` configured with a valid context

## Quick Start

### 1. Clone the repository

```bash
git clone https://github.com/sanjay14073/k8s-mcp-sre.git
cd k8s-mcp-sre
```

### 2. Install dependencies

```bash
uv sync --dev
```

### 3. Run linting and tests

```bash
uv run ruff check src tests
uv run pytest -v
```

### 4. Seed demo workloads (optional)

```bash
bash scripts/seed_failures.sh mcp-demo
```

This creates demo workloads that can be inspected using the diagnostic tools.

## VS Code Integration

The repository includes MCP configuration examples:

- `.mcp.json` — workspace-root MCP configuration.
- `.vscode/mcp.json` — VS Code-specific configuration.

Open the project in VS Code, start the MCP server using the configured client, and verify that the tools are available.

Example diagnostic operations:

- Run `topology_map` against `mcp-demo`.
- Run `rollout_status_bar` against `mcp-demo`.
- Run `diagnose_pod` against `crash-demo` in `mcp-demo`.
- Run `safe_scale` using `mode="dry_run"`.

## Docker

Build the container image:

```bash
docker build -t k8s-mcp-sre:local .
```

The Docker image is configured to run as a non-root user.

## Kubernetes Deployment with Helm

The Helm chart is located at:

```text
deploy/helm/
```

It includes Kubernetes resources for:

- ServiceAccount
- ClusterRole
- ClusterRoleBinding
- Deployment
- Service

Install the chart:

```bash
helm install k8s-mcp-sre ./deploy/helm \
  --namespace k8s-mcp-sre \
  --create-namespace
```

Check the deployment:

```bash
kubectl get pods -n k8s-mcp-sre
kubectl get svc -n k8s-mcp-sre
```

Ensure the configured RBAC permissions match the operations you intend to enable.

## Continuous Integration

GitHub Actions runs the CI workflow on pushes and pull requests targeting `main`.

The workflow performs:

1. Checks out the repository.
2. Sets up Python 3.13 and uv.
3. Installs project and development dependencies.
4. Runs Ruff lint checks.
5. Executes the pytest suite.

Workflow location:

```text
.github/workflows/ci.yml
```

You can view the workflow results under the repository's **Actions** tab.

## Cleanup

Remove the demo workloads:

```bash
bash scripts/cleanup_failures.sh mcp-demo
```

Uninstall the Helm release:

```bash
helm uninstall k8s-mcp-sre -n k8s-mcp-sre
```

## Project Status

The project includes Kubernetes diagnostic tools, guarded operational tools, unit tests, Docker packaging and Helm deployment resources.

Docker image builds and Kubernetes deployment behaviour should be validated against a running cluster before treating the deployment as production-ready.

## License

This project is licensed under the MIT License.