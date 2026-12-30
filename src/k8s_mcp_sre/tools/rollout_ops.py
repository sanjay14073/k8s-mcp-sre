from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from kubernetes.client import AppsV1Api
from kubernetes.client.exceptions import ApiException


@dataclass(frozen=True)
class RolloutActionResult:
    status: Literal["dry_run_ok", "applied", "blocked", "error"]
    action: Literal["restart", "rollback"]
    namespace: str
    deployment: str
    target_revision: int | None
    detail: str


def list_replica_set_revisions(
    apps_api: AppsV1Api, *, namespace: str, deployment: str
) -> list[dict[str, object]]:
    """Return ReplicaSets owned by deployment sorted by deployment.kubernetes.io/revision."""
    deploy = apps_api.read_namespaced_deployment(name=deployment, namespace=namespace)
    deploy_uid = deploy.metadata.uid
    rs_list = apps_api.list_namespaced_replica_set(namespace=namespace).items

    revisions: list[dict[str, object]] = []
    for rs in rs_list:
        owners = rs.metadata.owner_references or []
        if not any(o.kind == "Deployment" and o.uid == deploy_uid for o in owners):
            continue
        annotations = rs.metadata.annotations or {}
        rev_raw = annotations.get("deployment.kubernetes.io/revision", "0")
        try:
            rev = int(rev_raw)
        except ValueError:
            rev = 0
        revisions.append(
            {
                "name": rs.metadata.name,
                "revision": rev,
                "replicas": rs.spec.replicas or 0,
                "ready_replicas": rs.status.ready_replicas or 0,
            }
        )

    return sorted(revisions, key=lambda item: int(item["revision"]), reverse=True)


def safe_restart_rollout(
    apps_api: AppsV1Api,
    *,
    namespace: str,
    deployment: str,
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
    read_only: bool = False,
) -> RolloutActionResult:
    """Trigger a rolling restart via restartedAt annotation with dry-run support."""
    restarted_at = datetime.now(timezone.utc).isoformat()
    body = {
        "spec": {
            "template": {
                "metadata": {
                    "annotations": {"kubectl.kubernetes.io/restartedAt": restarted_at}
                }
            }
        }
    }

    if mode == "dry_run":
        try:
            apps_api.patch_namespaced_deployment(
                name=deployment, namespace=namespace, body=body, dry_run="All"
            )
        except ApiException as exc:
            return RolloutActionResult(
                "error", "restart", namespace, deployment, None, f"dry-run failed: {exc.reason}"
            )
        return RolloutActionResult(
            "dry_run_ok", "restart", namespace, deployment, None, "dry-run restart succeeded"
        )

    if read_only:
        return RolloutActionResult(
            "blocked", "restart", namespace, deployment, None, "K8S_MCP_READ_ONLY=true"
        )
    if not confirm:
        return RolloutActionResult(
            "blocked", "restart", namespace, deployment, None, "confirm=true required"
        )

    apps_api.patch_namespaced_deployment(name=deployment, namespace=namespace, body=body)
    return RolloutActionResult(
        "applied", "restart", namespace, deployment, None, f"restartedAt={restarted_at}"
    )