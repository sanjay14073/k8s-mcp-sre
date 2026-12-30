from __future__ import annotations

from typing import Any

from kubernetes.client.exceptions import ApiException

from k8s_mcp_sre.k8s_client import K8sClients
from k8s_mcp_sre.redactor import deduplicate_and_redact_logs, redact_text
from k8s_mcp_sre.visual import render_rollout_bars, render_topology_graph


def build_topology_report(clients: K8sClients, namespace: str) -> dict[str, Any]:
    deps = [d.metadata.name for d in clients.apps.list_namespaced_deployment(namespace).items]
    pods_raw = clients.core.list_namespaced_pod(namespace).items

    pod_tuples: list[tuple[str, str, int, str | None]] = []
    unhealthy = 0
    for p in pods_raw:
        name = p.metadata.name
        phase = p.status.phase or "Unknown"
        statuses = p.status.container_statuses or []
        restarts = sum(cs.restart_count or 0 for cs in statuses)
        waiting = None
        for cs in statuses:
            if cs.state and cs.state.waiting and cs.state.waiting.reason:
                waiting = cs.state.waiting.reason
                break
        if phase not in {"Running", "Succeeded"} or restarts > 0 or waiting:
            unhealthy += 1
        pod_tuples.append((name, phase, restarts, waiting))

    graph = render_topology_graph(namespace, deps, pod_tuples)
    return {
        "context": clients.context,
        "namespace": namespace,
        "deployment_count": len(deps),
        "pod_count": len(pod_tuples),
        "unhealthy_pods": unhealthy,
        "graph_markdown": f"```text\n{graph}\n```",
    }


def build_pod_diagnosis(
    clients: K8sClients,
    namespace: str,
    pod_name: str,
    tail_lines: int = 40,
    max_tail_cap: int = 200,
) -> dict[str, Any]:
    pod = clients.core.read_namespaced_pod(pod_name, namespace)
    events = clients.core.list_namespaced_event(
        namespace, field_selector=f"involvedObject.name={pod_name}"
    ).items

    containers = []
    for cs in pod.status.container_statuses or []:
        waiting_reason = cs.state.waiting.reason if cs.state and cs.state.waiting else None
        waiting_msg = redact_text(cs.state.waiting.message or "") if cs.state and cs.state.waiting else None
        last_term = None
        if cs.last_state and cs.last_state.terminated:
            last_term = {
                "exit_code": cs.last_state.terminated.exit_code,
                "reason": cs.last_state.terminated.reason,
            }
        containers.append(
            {
                "name": cs.name,
                "ready": bool(cs.ready),
                "restarts": int(cs.restart_count or 0),
                "waiting_reason": waiting_reason,
                "waiting_message": waiting_msg or None,
                "last_terminated": last_term,
            }
        )

    warnings = [
        {
            "reason": e.reason,
            "count": e.count or 1,
            "message": redact_text(e.message or ""),
        }
        for e in events
        if e.type != "Normal"
    ][-10:]

    clamped_tail = max(1, min(tail_lines, max_tail_cap))
    try:
        raw_logs = clients.core.read_namespaced_pod_log(
            pod_name, namespace, tail_lines=clamped_tail
        )
        logs = deduplicate_and_redact_logs(raw_logs, max_lines=30)
    except (ApiException, OSError, ValueError) as exc:
        logs = [f"[logs unavailable: {redact_text(str(exc))}]"]

    return {
        "context": clients.context,
        "namespace": namespace,
        "pod": pod_name,
        "phase": pod.status.phase or "Unknown",
        "node_name": pod.spec.node_name,
        "containers": containers,
        "warnings": warnings,
        "logs_tail": logs,
    }


def build_rollout_report(clients: K8sClients, namespace: str) -> dict[str, Any]:
    deps = clients.apps.list_namespaced_deployment(namespace).items
    rows: list[tuple[str, int, int, int]] = []
    degraded = 0
    for d in deps:
        name = d.metadata.name
        desired = int(d.spec.replicas or 0)
        ready = int(d.status.ready_replicas or 0)
        unavailable = int(d.status.unavailable_replicas or 0)
        if unavailable > 0 or ready < desired:
            degraded += 1
        rows.append((name, ready, desired, unavailable))

    chart = render_rollout_bars(namespace, rows)
    return {
        "context": clients.context,
        "namespace": namespace,
        "deployment_count": len(rows),
        "degraded_deployments": degraded,
        "chart_markdown": f"```text\n{chart}\n```",
    }


def scale_deployment(
    clients: K8sClients,
    namespace: str,
    deployment: str,
    replicas: int,
    mode: str,
    confirm: bool,
    read_only: bool,
    max_replicas: int,
) -> dict[str, Any]:
    if mode not in {"dry_run", "apply"}:
        raise ValueError("mode must be 'dry_run' or 'apply'.")
    if replicas < 0 or replicas > max_replicas:
        raise ValueError(f"replicas must be between 0 and {max_replicas}.")
    if mode == "apply":
        if read_only:
            return {
                "status": "blocked",
                "reason": "Server is in read-only mode (K8S_MCP_READ_ONLY=true).",
            }
        if not confirm:
            return {
                "status": "blocked",
                "reason": "Explicit confirmation required (confirm=True).",
            }

    dry_run = "All" if mode == "dry_run" else None
    patched = clients.apps.patch_namespaced_deployment_scale(
        deployment,
        namespace,
        body={"spec": {"replicas": replicas}},
        dry_run=dry_run,
    )
    return {
        "status": "dry_run_ok" if mode == "dry_run" else "applied",
        "context": clients.context,
        "namespace": namespace,
        "deployment": deployment,
        "target_replicas": int(patched.spec.replicas or replicas),
    }