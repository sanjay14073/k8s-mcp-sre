from __future__ import annotations

import os
from dataclasses import dataclass


def _env_int(name: str, default: int, *, min_value: int | None = None) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    if min_value is not None and value < min_value:
        return default
    return value


def _env_float(name: str, default: float, *, min_value: float | None = None) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if min_value is not None and value < min_value:
        return default
    return value


@dataclass(frozen=True)
class ServerConfig:
    read_only: bool
    transport: str
    host: str
    port: int
    max_replicas: int
    log_tail_cap: int
    allowed_namespaces: frozenset[str]
    audit_log_path: str | None
    request_timeout_s: float

    @classmethod
    def from_env(cls) -> ServerConfig:
        raw_ns = os.getenv("K8S_MCP_ALLOWED_NAMESPACES", "").strip()
        allowed_ns = frozenset(x.strip() for x in raw_ns.split(",") if x.strip())
        audit_path = os.getenv("K8S_MCP_AUDIT_LOG", "").strip() or None
        host = os.getenv("K8S_MCP_HOST", "127.0.0.1").strip() or "127.0.0.1"
        transport = os.getenv("K8S_MCP_TRANSPORT", "stdio").strip().lower() or "stdio"
        return cls(
            read_only=os.getenv("K8S_MCP_READ_ONLY", "true").strip().lower() in {"1", "true", "yes"},
            transport=transport,
            host=host,
            port=_env_int("K8S_MCP_PORT", 8000, min_value=1),
            max_replicas=_env_int("K8S_MCP_MAX_REPLICAS", 25, min_value=0),
            log_tail_cap=_env_int("K8S_MCP_LOG_TAIL_CAP", 200, min_value=1),
            allowed_namespaces=allowed_ns,
            audit_log_path=audit_path,
            request_timeout_s=_env_float("K8S_MCP_TIMEOUT_S", 15.0, min_value=0.1),
        )

    def check_namespace(self, namespace: str) -> None:
        if self.allowed_namespaces and namespace not in self.allowed_namespaces:
            raise PermissionError(
                f"Namespace '{namespace}' is not in K8S_MCP_ALLOWED_NAMESPACES."
            )