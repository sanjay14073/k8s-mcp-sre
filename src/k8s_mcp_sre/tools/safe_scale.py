from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from kubernetes.client import ApiClient, AppsV1Api
from kubernetes.client.exceptions import ApiException


@dataclass(frozen=True)
class ScaleResult:
    status: Literal["dry_run_ok", "applied", "blocked", "error"]
    namespace: str
    deployment: str
    replicas: int
    detail: str


def safe_scale(
    apps_api: AppsV1Api,
    *,
    namespace: str,
    deployment: str,
    replicas: int,
    mode: Literal["dry_run", "apply"] = "dry_run",
    confirm: bool = False,
    read_only: bool = True,
) -> ScaleResult:
    """Scale a Deployment with server-side dry-run and read-only enforcement."""
    if replicas < 0:
        return ScaleResult(
            status="error",
            namespace=namespace,
            deployment=deployment,
            replicas=replicas,
            detail="replicas must be greater than or equal to 0",
        )

    body = {"spec": {"replicas": replicas}}

    if mode == "dry_run":
        try:
            # Kubernetes Python client expects dry_run as a string ("All"), not a list.
            apps_api.patch_namespaced_deployment_scale(
                name=deployment,
                namespace=namespace,
                body=body,
                dry_run="All",
            )
        except ApiException as exc:
            return ScaleResult(
                status="error",
                namespace=namespace,
                deployment=deployment,
                replicas=replicas,
                detail=f"dry-run rejected by Kubernetes API ({exc.status}): {exc.reason}",
            )
        except TypeError as exc:
            return ScaleResult(
                status="error",
                namespace=namespace,
                deployment=deployment,
                replicas=replicas,
                detail=f"dry-run client argument mismatch: {exc}",
            )

        return ScaleResult(
            status="dry_run_ok",
            namespace=namespace,
            deployment=deployment,
            replicas=replicas,
            detail="server-side dry-run succeeded; no replicas mutated",
        )

    if read_only:
        return ScaleResult(
            status="blocked",
            namespace=namespace,
            deployment=deployment,
            replicas=replicas,
            detail="blocked by K8S_MCP_READ_ONLY=true",
        )

    if not confirm:
        return ScaleResult(
            status="blocked",
            namespace=namespace,
            deployment=deployment,
            replicas=replicas,
            detail="apply requires confirm=true",
        )

    try:
        apps_api.patch_namespaced_deployment_scale(
            name=deployment,
            namespace=namespace,
            body=body,
        )
    except ApiException as exc:
        return ScaleResult(
            status="error",
            namespace=namespace,
            deployment=deployment,
            replicas=replicas,
            detail=f"apply failed ({exc.status}): {exc.reason}",
        )

    return ScaleResult(
        status="applied",
        namespace=namespace,
        deployment=deployment,
        replicas=replicas,
        detail=f"scaled {deployment} to {replicas} replicas",
    )


def build_apps_api(api_client: ApiClient) -> AppsV1Api:
    return AppsV1Api(api_client=api_client)