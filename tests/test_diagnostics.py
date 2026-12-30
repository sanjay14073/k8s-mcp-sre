from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from k8s_mcp_sre.config import ServerConfig
from k8s_mcp_sre.diagnostics import (
    build_pod_diagnosis,
    build_rollout_report,
    build_topology_report,
    scale_deployment,
)
from k8s_mcp_sre.k8s_client import K8sClients
from k8s_mcp_sre.redactor import deduplicate_and_redact_logs


def test_redactor_masks_secrets_and_deduplicates():
    raw = """
    DB_POOL_EXHAUSTED token=secret_xyz_123
    DB_POOL_EXHAUSTED token=secret_xyz_123
    Authorization: Bearer abc.def.ghi
    """
    lines = deduplicate_and_redact_logs(raw)
    assert len(lines) == 2
    assert "secret_xyz_123" not in lines[0]
    assert "[REDACTED]" in lines[0]
    assert "(x2)" in lines[0]
    assert "Bearer [REDACTED]" in lines[1]


def test_config_namespace_allowlist():
    cfg = ServerConfig(
        read_only=True,
        transport="stdio",
        host="127.0.0.1",
        port=8000,
        max_replicas=25,
        log_tail_cap=200,
        allowed_namespaces=frozenset({"mcp-demo"}),
        audit_log_path=None,
        request_timeout_s=15.0,
    )
    cfg.check_namespace("mcp-demo")
    with pytest.raises(PermissionError):
        cfg.check_namespace("kube-system")


def test_topology_and_rollout_and_safe_scale():
    core = MagicMock()
    apps = MagicMock()

    dep = SimpleNamespace(
        metadata=SimpleNamespace(name="checkout-api"),
        spec=SimpleNamespace(replicas=2),
        status=SimpleNamespace(ready_replicas=1, unavailable_replicas=1),
    )
    apps.list_namespaced_deployment.return_value = SimpleNamespace(items=[dep])
    apps.patch_namespaced_deployment_scale.return_value = SimpleNamespace(
        spec=SimpleNamespace(replicas=4)
    )

    pod = SimpleNamespace(
        metadata=SimpleNamespace(name="checkout-api-abc"),
        spec=SimpleNamespace(node_name="node-1"),
        status=SimpleNamespace(
            phase="Running",
            container_statuses=[
                SimpleNamespace(
                    name="app",
                    ready=False,
                    restart_count=3,
                    state=SimpleNamespace(
                        waiting=SimpleNamespace(reason="CrashLoopBackOff", message="boom"),
                        terminated=None,
                    ),
                    last_state=SimpleNamespace(
                        terminated=SimpleNamespace(exit_code=1, reason="Error")
                    ),
                )
            ],
        ),
    )
    core.list_namespaced_pod.return_value = SimpleNamespace(items=[pod])
    core.read_namespaced_pod.return_value = pod
    core.list_namespaced_event.return_value = SimpleNamespace(items=[])
    core.read_namespaced_pod_log.return_value = "err1\nerr1\n"

    clients = K8sClients(core=core, apps=apps, context="rancher-desktop")

    topo = build_topology_report(clients, "default")
    assert topo["unhealthy_pods"] == 1
    assert "CrashLoopBackOff" in topo["graph_markdown"]

    rollout = build_rollout_report(clients, "default")
    assert rollout["degraded_deployments"] == 1
    assert "checkout-api" in rollout["chart_markdown"]

    diag = build_pod_diagnosis(clients, "default", "checkout-api-abc")
    assert diag["logs_tail"] == ["err1 (x2)"]

    blocked = scale_deployment(
        clients, "default", "checkout-api", 4, "apply", confirm=False, read_only=True, max_replicas=25
    )
    assert blocked["status"] == "blocked"

    dry = scale_deployment(
        clients, "default", "checkout-api", 4, "dry_run", confirm=False, read_only=True, max_replicas=25
    )
    assert dry["status"] == "dry_run_ok"
    apps.patch_namespaced_deployment_scale.assert_called_with(
        "checkout-api", "default", body={"spec": {"replicas": 4}}, dry_run=["All"]
    )
