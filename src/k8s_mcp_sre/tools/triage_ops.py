from __future__ import annotations

from dataclasses import dataclass

from kubernetes.client import CoreV1Api


@dataclass(frozen=True)
class EndpointFinding:
    service: str
    ready_addresses: int
    not_ready_addresses: int
    healthy: bool


@dataclass(frozen=True)
class PvcFinding:
    name: str
    phase: str
    storage_class: str | None
    capacity: str | None


@dataclass(frozen=True)
class NodePressureFinding:
    node: str
    ready: bool
    pressures: list[str]


def service_endpoints_check(core_api: CoreV1Api, *, namespace: str) -> list[EndpointFinding]:
    """Check ready and not-ready endpoint addresses for Services in a namespace."""
    endpoints_list = core_api.list_namespaced_endpoints(namespace=namespace).items
    findings: list[EndpointFinding] = []

    for ep in endpoints_list:
        ready = 0
        not_ready = 0
        for subset in ep.subsets or []:
            ready += len(subset.addresses or [])
            not_ready += len(subset.not_ready_addresses or [])
        findings.append(
            EndpointFinding(
                service=ep.metadata.name,
                ready_addresses=ready,
                not_ready_addresses=not_ready,
                healthy=ready > 0 and not_ready == 0,
            )
        )
    return findings


def pvc_storage_health(core_api: CoreV1Api, *, namespace: str) -> list[PvcFinding]:
    """Report PVC phases, storage classes, and bound capacities."""
    pvcs = core_api.list_namespaced_persistent_volume_claim(namespace=namespace).items
    return [
        PvcFinding(
            name=pvc.metadata.name,
            phase=pvc.status.phase or "Unknown",
            storage_class=pvc.spec.storage_class_name,
            capacity=(pvc.status.capacity or {}).get("storage"),
        )
        for pvc in pvcs
    ]


def node_pressure_report(core_api: CoreV1Api) -> list[NodePressureFinding]:
    """Inspect cluster nodes for Ready status and active pressure conditions."""
    pressure_types = {"MemoryPressure", "DiskPressure", "PIDPressure", "NetworkUnavailable"}
    nodes = core_api.list_node().items
    findings: list[NodePressureFinding] = []

    for node in nodes:
        ready = False
        active_pressures: list[str] = []
        for cond in node.status.conditions or []:
            if cond.type == "Ready" and cond.status == "True":
                ready = True
            elif cond.type in pressure_types and cond.status == "True":
                active_pressures.append(cond.type)
        findings.append(
            NodePressureFinding(
                node=node.metadata.name,
                ready=ready,
                pressures=active_pressures,
            )
        )
    return findings