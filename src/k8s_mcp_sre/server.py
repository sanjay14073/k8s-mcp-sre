from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from k8s_mcp_sre.diagnostics import (
    build_pod_diagnosis as diagnose_pod_report,
    build_rollout_report as rollout_status_report,
    build_topology_report,
    scale_deployment,
)
from k8s_mcp_sre.k8s_client import K8sClients, load_k8s_clients
from k8s_mcp_sre.policy import authorize_mutation, enforce_namespace
from k8s_mcp_sre.tools.crud_ops import (
    CrudKind,
    k8s_create,
    k8s_delete,
    k8s_get,
    k8s_list,
    k8s_patch,
)
from k8s_mcp_sre.tools.rollout_ops import list_replica_set_revisions, safe_restart_rollout
from k8s_mcp_sre.tools.triage_ops import (
    node_pressure_report,
    pvc_storage_health,
    service_endpoints_check,
)

mcp = MCPServer("k8s-mcp-sre")
clients: K8sClients = load_k8s_clients()


def _read_only_enabled() -> bool:
    return os.getenv("K8S_MCP_READ_ONLY", "true").strip().lower() in {"1", "true", "yes", "on"}


def _max_replicas() -> int:
    raw = os.getenv("K8S_MCP_MAX_REPLICAS", "10").strip()
    try:
        return max(0, int(raw))
    except ValueError:
        return 10


def _audit_log_path() -> Path:
    raw = os.getenv("K8S_MCP_AUDIT_LOG", "audit.jsonl").strip()
    return Path(raw or "audit.jsonl")


def _append_audit(
    *,
    tool: str,
    namespace: str | None,
    target: str | None,
    mode: str,
    outcome: str,
    detail: str = "",
) -> None:
    path = _audit_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "context": clients.context,
        "tool": tool,
        "namespace": namespace,
        "target": target,
        "mode": mode,
        "read_only": _read_only_enabled(),
        "outcome": outcome,
        "detail": detail,
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def _guard_namespace(
    tool: str,
    namespace: str | None,
    target: str | None,
    mode: str = "read",
) -> dict[str, Any] | None:
    decision = enforce_namespace(namespace)
    if decision.allowed:
        return None
    _append_audit(
        tool=tool,
        namespace=namespace,
        target=target,
        mode=mode,
        outcome="blocked",
        detail=decision.reason,
    )
    return {"status": "blocked", "reason": decision.reason}


@mcp.tool()
def topology_map(namespace: str) -> dict[str, Any]:
    """Summarize Deployments, ReplicaSets, Pods, and unhealthy workloads in a namespace."""
    blocked = _guard_namespace("topology_map", namespace, None, "read")
    if blocked:
        return blocked
    report = build_topology_report(clients, namespace)
    _append_audit(tool="topology_map", namespace=namespace, target=None, mode="read", outcome="ok")
    return report


@mcp.tool()
def rollout_status_bar(namespace: str) -> dict[str, Any]:
    """Report Deployment readiness and degraded counts for a namespace."""
    blocked = _guard_namespace("rollout_status_bar", namespace, None, "read")
    if blocked:
        return blocked
    report = rollout_status_report(clients, namespace)
    _append_audit(tool="rollout_status_bar", namespace=namespace, target=None, mode="read", outcome="ok")
    return report


@mcp.tool()
def diagnose_pod(namespace: str, pod: str) -> dict[str, Any]:
    """Diagnose Pod status, termination exit codes, redacted logs, and warning events."""
    blocked = _guard_namespace("diagnose_pod", namespace, pod, "read")
    if blocked:
        return blocked
    report = diagnose_pod_report(clients, namespace, pod)
    _append_audit(tool="diagnose_pod", namespace=namespace, target=pod, mode="read", outcome="ok")
    return report


@mcp.tool()
def safe_scale(
    namespace: str,
    deployment: str,
    replicas: int,
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
) -> dict[str, Any]:
    """Scale a Deployment using server-side dry_run='All' before any apply."""
    read_only = _read_only_enabled()
    decision = authorize_mutation(
        namespace=namespace,
        mode=mode,
        confirm=confirm,
        is_delete=False,
    )
    if not decision.allowed:
        _append_audit(
            tool="safe_scale",
            namespace=namespace,
            target=deployment,
            mode=mode,
            outcome="blocked",
            detail=decision.reason,
        )
        return {"status": "blocked", "reason": decision.reason}

    try:
        patched = scale_deployment(
            clients,
            namespace=namespace,
            deployment=deployment,
            replicas=replicas,
            mode=mode,
            confirm=confirm,
            read_only=read_only,
            max_replicas=_max_replicas(),
        )
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        _append_audit(
            tool="safe_scale",
            namespace=namespace,
            target=deployment,
            mode=mode,
            outcome="error",
            detail=detail,
        )
        raise ToolError(f"safe_scale failed: {detail}") from exc

    outcome = str(patched.get("status", "ok")) if isinstance(patched, dict) else "ok"
    _append_audit(
        tool="safe_scale",
        namespace=namespace,
        target=deployment,
        mode=mode,
        outcome=outcome,
        detail=f"target_replicas={replicas}",
    )
    return patched


@mcp.tool()
def check_service_endpoints(namespace: str) -> list[dict[str, Any]] | dict[str, Any]:
    """Check ready and not-ready endpoint addresses for Services in a namespace."""
    blocked = _guard_namespace("check_service_endpoints", namespace, None, "read")
    if blocked:
        return blocked
    findings = [asdict(item) for item in service_endpoints_check(clients.core, namespace=namespace)]
    _append_audit(
        tool="check_service_endpoints",
        namespace=namespace,
        target=None,
        mode="read",
        outcome="ok",
        detail=f"services={len(findings)}",
    )
    return findings


@mcp.tool()
def check_pvc_health(namespace: str) -> list[dict[str, Any]] | dict[str, Any]:
    """Report PVC phases, storage classes, and bound capacities."""
    blocked = _guard_namespace("check_pvc_health", namespace, None, "read")
    if blocked:
        return blocked
    findings = [asdict(item) for item in pvc_storage_health(clients.core, namespace=namespace)]
    _append_audit(
        tool="check_pvc_health",
        namespace=namespace,
        target=None,
        mode="read",
        outcome="ok",
        detail=f"pvcs={len(findings)}",
    )
    return findings


@mcp.tool()
def check_node_pressure() -> list[dict[str, Any]]:
    """Inspect cluster nodes for Ready status and active pressure conditions."""
    findings = [asdict(item) for item in node_pressure_report(clients.core)]
    _append_audit(
        tool="check_node_pressure",
        namespace=None,
        target=None,
        mode="read",
        outcome="ok",
        detail=f"nodes={len(findings)}",
    )
    return findings


@mcp.tool()
def rollout_history(namespace: str, deployment: str) -> list[dict[str, Any]] | dict[str, Any]:
    """Return ReplicaSets owned by a Deployment sorted by revision descending."""
    blocked = _guard_namespace("rollout_history", namespace, deployment, "read")
    if blocked:
        return blocked
    revisions = list_replica_set_revisions(clients.apps, namespace=namespace, deployment=deployment)
    _append_audit(
        tool="rollout_history",
        namespace=namespace,
        target=deployment,
        mode="read",
        outcome="ok",
        detail=f"revisions={len(revisions)}",
    )
    return revisions


@mcp.tool()
def safe_restart(
    namespace: str,
    deployment: str,
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
) -> dict[str, Any]:
    """Trigger a rolling restart via restartedAt annotation with dry-run support."""
    decision = authorize_mutation(
        namespace=namespace,
        mode=mode,
        confirm=confirm,
        is_delete=False,
    )
    if not decision.allowed:
        _append_audit(
            tool="safe_restart",
            namespace=namespace,
            target=deployment,
            mode=mode,
            outcome="blocked",
            detail=decision.reason,
        )
        return {"status": "blocked", "reason": decision.reason}

    try:
        result = safe_restart_rollout(
            clients.apps,
            namespace=namespace,
            deployment=deployment,
            mode=mode,
            confirm=confirm,
            read_only=_read_only_enabled(),
        )
    except Exception as exc:
        detail = f"{type(exc).__name__}: {exc}"
        _append_audit(
            tool="safe_restart",
            namespace=namespace,
            target=deployment,
            mode=mode,
            outcome="error",
            detail=detail,
        )
        raise ToolError(f"safe_restart failed: {detail}") from exc

    payload = asdict(result)
    _append_audit(
        tool="safe_restart",
        namespace=namespace,
        target=deployment,
        mode=mode,
        outcome=result.status,
        detail=result.detail,
    )
    return payload


@mcp.tool()
def list_resources(
    kind: CrudKind,
    namespace: str,
    label_selector: str | None = None,
) -> dict[str, Any]:
    """List namespaced Kubernetes resources for supported non-secret kinds."""
    res = k8s_list(clients, kind=kind, namespace=namespace, label_selector=label_selector)
    _append_audit(
        tool="list_resources",
        namespace=namespace,
        target=kind,
        mode="read",
        outcome=res.status,
        detail=res.detail,
    )
    return asdict(res)


@mcp.tool()
def get_resource(kind: CrudKind, namespace: str, name: str) -> dict[str, Any]:
    """Fetch metadata and safe summary fields for a namespaced Kubernetes resource."""
    res = k8s_get(clients, kind=kind, namespace=namespace, name=name)
    _append_audit(
        tool="get_resource",
        namespace=namespace,
        target=f"{kind}/{name}",
        mode="read",
        outcome=res.status,
        detail=res.detail,
    )
    return asdict(res)


@mcp.tool()
def create_resource(
    kind: CrudKind,
    namespace: str,
    manifest: dict[str, Any],
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a namespaced resource using server-side dry_run='All' before apply."""
    res = k8s_create(
        clients,
        kind=kind,
        namespace=namespace,
        manifest=manifest,
        mode=mode,
        confirm=confirm,
    )
    _append_audit(
        tool="create_resource",
        namespace=namespace,
        target=f"{kind}/{res.name}",
        mode=mode,
        outcome=res.status,
        detail=res.detail,
    )
    return asdict(res)


@mcp.tool()
def patch_resource(
    kind: CrudKind,
    namespace: str,
    name: str,
    patch: dict[str, Any],
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
) -> dict[str, Any]:
    """Patch a namespaced resource using strategic/JSON merge patch with dry-run support."""
    res = k8s_patch(
        clients,
        kind=kind,
        namespace=namespace,
        name=name,
        patch=patch,
        mode=mode,
        confirm=confirm,
    )
    _append_audit(
        tool="patch_resource",
        namespace=namespace,
        target=f"{kind}/{name}",
        mode=mode,
        outcome=res.status,
        detail=res.detail,
    )
    return asdict(res)


@mcp.tool()
def delete_resource(
    kind: CrudKind,
    namespace: str,
    name: str,
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
) -> dict[str, Any]:
    """Delete a namespaced resource; requires K8S_MCP_ALLOW_DELETE=true and confirm=True for apply."""
    res = k8s_delete(
        clients,
        kind=kind,
        namespace=namespace,
        name=name,
        mode=mode,
        confirm=confirm,
    )
    _append_audit(
        tool="delete_resource",
        namespace=namespace,
        target=f"{kind}/{name}",
        mode=mode,
        outcome=res.status,
        detail=res.detail,
    )
    return asdict(res)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()