from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from kubernetes import client
from kubernetes.client.exceptions import ApiException

from k8s_mcp_sre.policy import ALLOWED_KINDS, authorize_crud

CrudKind = Literal["Pod", "Service", "ConfigMap", "Deployment", "Job", "Ingress"]
CrudMode = Literal["dry_run", "apply"]


@dataclass(frozen=True)
class CrudResult:
    status: Literal["ok", "dry_run_ok", "applied", "blocked", "error"]
    action: Literal["list", "get", "create", "patch", "delete"]
    kind: str
    namespace: str
    name: str | None
    detail: str
    data: Any = None


def _api_clients(clients: Any) -> tuple[Any, Any, Any, Any]:
    api_client = clients.core.api_client
    core = clients.core
    apps = clients.apps
    batch = getattr(clients, "batch", None) or client.BatchV1Api(api_client)
    networking = getattr(clients, "networking", None) or client.NetworkingV1Api(api_client)
    return core, apps, batch, networking


def _validate_kind_shape(kind: str) -> str | None:
    if kind not in ALLOWED_KINDS:
        return f"unsupported kind {kind}; expected one of {sorted(ALLOWED_KINDS)}"
    return None


def _serialize_meta(obj: Any) -> dict[str, Any]:
    meta = getattr(obj, "metadata", None)
    return {
        "name": getattr(meta, "name", None),
        "namespace": getattr(meta, "namespace", None),
        "uid": getattr(meta, "uid", None),
        "resource_version": getattr(meta, "resource_version", None),
        "labels": getattr(meta, "labels", None) or {},
    }


def k8s_list(
    clients: Any,
    *,
    kind: CrudKind,
    namespace: str,
    label_selector: str | None = None,
) -> CrudResult:
    shape_err = _validate_kind_shape(kind)
    if shape_err:
        return CrudResult("blocked", "list", kind, namespace, None, shape_err)

    decision = authorize_crud(kind=kind, namespace=namespace, action="read")
    if not decision.allowed:
        return CrudResult("blocked", "list", kind, namespace, None, decision.reason)

    core, apps, batch, networking = _api_clients(clients)
    kwargs: dict[str, Any] = {"namespace": namespace}
    if label_selector:
        kwargs["label_selector"] = label_selector

    try:
        if kind == "Pod":
            items = core.list_namespaced_pod(**kwargs).items
        elif kind == "Service":
            items = core.list_namespaced_service(**kwargs).items
        elif kind == "ConfigMap":
            items = core.list_namespaced_config_map(**kwargs).items
        elif kind == "Deployment":
            items = apps.list_namespaced_deployment(**kwargs).items
        elif kind == "Job":
            items = batch.list_namespaced_job(**kwargs).items
        else:
            items = networking.list_namespaced_ingress(**kwargs).items
    except ApiException as exc:
        return CrudResult("error", "list", kind, namespace, None, f"API error: {exc.reason}")

    rows = [_serialize_meta(item) for item in items]
    return CrudResult("ok", "list", kind, namespace, None, f"count={len(rows)}", rows)


def k8s_get(clients: Any, *, kind: CrudKind, namespace: str, name: str) -> CrudResult:
    shape_err = _validate_kind_shape(kind)
    if shape_err:
        return CrudResult("blocked", "get", kind, namespace, name, shape_err)

    decision = authorize_crud(kind=kind, namespace=namespace, action="read")
    if not decision.allowed:
        return CrudResult("blocked", "get", kind, namespace, name, decision.reason)

    core, apps, batch, networking = _api_clients(clients)
    try:
        if kind == "Pod":
            obj = core.read_namespaced_pod(name=name, namespace=namespace)
        elif kind == "Service":
            obj = core.read_namespaced_service(name=name, namespace=namespace)
        elif kind == "ConfigMap":
            obj = core.read_namespaced_config_map(name=name, namespace=namespace)
        elif kind == "Deployment":
            obj = apps.read_namespaced_deployment(name=name, namespace=namespace)
        elif kind == "Job":
            obj = batch.read_namespaced_job(name=name, namespace=namespace)
        else:
            obj = networking.read_namespaced_ingress(name=name, namespace=namespace)
    except ApiException as exc:
        return CrudResult("error", "get", kind, namespace, name, f"API error: {exc.reason}")

    payload: dict[str, Any] = {"metadata": _serialize_meta(obj)}
    if kind == "ConfigMap":
        payload["keys"] = sorted((obj.data or {}).keys())
    elif kind == "Deployment":
        payload["replicas"] = obj.spec.replicas
        payload["ready_replicas"] = obj.status.ready_replicas or 0
    return CrudResult("ok", "get", kind, namespace, name, "fetched", payload)


def k8s_create(
    clients: Any,
    *,
    kind: CrudKind,
    namespace: str,
    manifest: dict[str, Any],
    mode: CrudMode = "dry_run",
    confirm: bool = False,
) -> CrudResult:
    name = (manifest.get("metadata") or {}).get("name")
    shape_err = _validate_kind_shape(kind)
    if shape_err:
        return CrudResult("blocked", "create", kind, namespace, name, shape_err)

    decision = authorize_crud(
        kind=kind,
        namespace=namespace,
        action="create",
        mode=mode,
        confirm=confirm,
    )
    if not decision.allowed:
        return CrudResult("blocked", "create", kind, namespace, name, decision.reason)

    core, apps, batch, networking = _api_clients(clients)
    dry_run = "All" if mode == "dry_run" else None

    try:
        if kind == "Service":
            core.create_namespaced_service(namespace=namespace, body=manifest, dry_run=dry_run)
        elif kind == "ConfigMap":
            core.create_namespaced_config_map(namespace=namespace, body=manifest, dry_run=dry_run)
        elif kind == "Deployment":
            apps.create_namespaced_deployment(namespace=namespace, body=manifest, dry_run=dry_run)
        elif kind == "Job":
            batch.create_namespaced_job(namespace=namespace, body=manifest, dry_run=dry_run)
        else:
            networking.create_namespaced_ingress(namespace=namespace, body=manifest, dry_run=dry_run)
    except ApiException as exc:
        return CrudResult("error", "create", kind, namespace, name, f"API error: {exc.reason}")

    status = "dry_run_ok" if mode == "dry_run" else "applied"
    return CrudResult(status, "create", kind, namespace, name, f"create {status}")


def k8s_patch(
    clients: Any,
    *,
    kind: CrudKind,
    namespace: str,
    name: str,
    patch: dict[str, Any],
    mode: CrudMode = "dry_run",
    confirm: bool = False,
) -> CrudResult:
    shape_err = _validate_kind_shape(kind)
    if shape_err:
        return CrudResult("blocked", "patch", kind, namespace, name, shape_err)

    decision = authorize_crud(
        kind=kind,
        namespace=namespace,
        action="update",
        mode=mode,
        confirm=confirm,
    )
    if not decision.allowed:
        return CrudResult("blocked", "patch", kind, namespace, name, decision.reason)

    core, apps, _, networking = _api_clients(clients)
    dry_run = "All" if mode == "dry_run" else None

    try:
        if kind == "Service":
            core.patch_namespaced_service(name=name, namespace=namespace, body=patch, dry_run=dry_run)
        elif kind == "ConfigMap":
            core.patch_namespaced_config_map(name=name, namespace=namespace, body=patch, dry_run=dry_run)
        elif kind == "Deployment":
            apps.patch_namespaced_deployment(name=name, namespace=namespace, body=patch, dry_run=dry_run)
        else:
            networking.patch_namespaced_ingress(name=name, namespace=namespace, body=patch, dry_run=dry_run)
    except ApiException as exc:
        return CrudResult("error", "patch", kind, namespace, name, f"API error: {exc.reason}")

    status = "dry_run_ok" if mode == "dry_run" else "applied"
    return CrudResult(status, "patch", kind, namespace, name, f"patch {status}")


def k8s_delete(
    clients: Any,
    *,
    kind: CrudKind,
    namespace: str,
    name: str,
    mode: CrudMode = "dry_run",
    confirm: bool = False,
) -> CrudResult:
    shape_err = _validate_kind_shape(kind)
    if shape_err:
        return CrudResult("blocked", "delete", kind, namespace, name, shape_err)

    decision = authorize_crud(
        kind=kind,
        namespace=namespace,
        action="delete",
        mode=mode,
        confirm=confirm,
    )
    if not decision.allowed:
        return CrudResult("blocked", "delete", kind, namespace, name, decision.reason)

    core, apps, batch, networking = _api_clients(clients)
    dry_run = "All" if mode == "dry_run" else None

    try:
        if kind == "Pod":
            core.delete_namespaced_pod(name=name, namespace=namespace, dry_run=dry_run)
        elif kind == "Service":
            core.delete_namespaced_service(name=name, namespace=namespace, dry_run=dry_run)
        elif kind == "ConfigMap":
            core.delete_namespaced_config_map(name=name, namespace=namespace, dry_run=dry_run)
        elif kind == "Deployment":
            apps.delete_namespaced_deployment(name=name, namespace=namespace, dry_run=dry_run)
        elif kind == "Job":
            batch.delete_namespaced_job(name=name, namespace=namespace, dry_run=dry_run)
        else:
            networking.delete_namespaced_ingress(name=name, namespace=namespace, dry_run=dry_run)
    except ApiException as exc:
        return CrudResult("error", "delete", kind, namespace, name, f"API error: {exc.reason}")

    status = "dry_run_ok" if mode == "dry_run" else "applied"
    return CrudResult(status, "delete", kind, namespace, name, f"delete {status}")