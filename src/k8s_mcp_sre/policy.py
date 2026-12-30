from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

CrudAction = Literal["read", "create", "update", "delete"]
MutationMode = Literal["dry_run", "apply"]

ALLOWED_KINDS: set[str] = {"Pod", "Service", "ConfigMap", "Deployment", "Job", "Ingress"}
MUTABLE_KINDS: set[str] = {"Service", "ConfigMap", "Deployment", "Job", "Ingress"}
BLOCKED_KINDS: set[str] = {"Secret", "ClusterRole", "ClusterRoleBinding"}


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def allowed_namespaces() -> set[str] | None:
    raw = os.getenv("K8S_MCP_ALLOWED_NAMESPACES", "").strip()
    if not raw:
        return None
    return {ns.strip() for ns in raw.split(",") if ns.strip()}


def enforce_namespace(namespace: str | None) -> PolicyDecision:
    if namespace is None:
        return PolicyDecision(True, "cluster-scoped")
    ns_allow = allowed_namespaces()
    if ns_allow is None:
        return PolicyDecision(True, "unrestricted")
    if namespace not in ns_allow:
        return PolicyDecision(
            False,
            f"namespace '{namespace}' is outside K8S_MCP_ALLOWED_NAMESPACES ({sorted(ns_allow)})",
        )
    return PolicyDecision(True, "allowed")


def authorize_mutation(
    *,
    namespace: str,
    mode: MutationMode = "dry_run",
    confirm: bool = False,
    is_delete: bool = False,
) -> PolicyDecision:
    ns_check = enforce_namespace(namespace)
    if not ns_check.allowed:
        return ns_check

    if mode == "dry_run":
        return PolicyDecision(True, "dry_run allowed")

    if _env_flag("K8S_MCP_READ_ONLY", True):
        return PolicyDecision(False, "K8S_MCP_READ_ONLY=true")
    if is_delete and not _env_flag("K8S_MCP_ALLOW_DELETE", False):
        return PolicyDecision(False, "delete disabled (K8S_MCP_ALLOW_DELETE=true required)")
    if not confirm:
        return PolicyDecision(False, "confirm=true required")

    return PolicyDecision(True, "mutation authorized")


def authorize_crud(
    *,
    kind: str,
    namespace: str,
    action: CrudAction,
    mode: MutationMode = "dry_run",
    confirm: bool = False,
) -> PolicyDecision:
    if kind in BLOCKED_KINDS:
        return PolicyDecision(False, f"kind {kind} is blocked by policy")
    if kind not in ALLOWED_KINDS:
        return PolicyDecision(False, f"kind {kind} is not in allowlist")

    ns_check = enforce_namespace(namespace)
    if not ns_check.allowed:
        return ns_check

    if action == "read":
        return PolicyDecision(True, "read allowed")

    if kind not in MUTABLE_KINDS:
        return PolicyDecision(False, f"kind {kind} does not support {action}")
    if kind == "Pod" and action == "create":
        return PolicyDecision(False, "direct Pod create disabled")
    if kind == "Job" and action == "update":
        return PolicyDecision(False, "Job patch not supported")

    return authorize_mutation(
        namespace=namespace,
        mode=mode,
        confirm=confirm,
        is_delete=(action == "delete"),
    )