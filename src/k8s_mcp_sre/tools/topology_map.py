from __future__ import annotations

from dataclasses import dataclass, field

from kubernetes.client import AppsV1Api, CoreV1Api


@dataclass
class PodSummary:
    name: str
    phase: str
    ready: bool
    restarts: int
    waiting_reason: str | None = None


@dataclass
class ReplicaSetNode:
    name: str
    uid: str
    pods: list[PodSummary] = field(default_factory=list)


@dataclass
class DeploymentNode:
    name: str
    uid: str
    replica_sets: list[ReplicaSetNode] = field(default_factory=list)


@dataclass
class TopologyMap:
    namespace: str
    deployments: list[DeploymentNode]
    standalone_pods: list[PodSummary]
    unhealthy_pods: list[str]

    def render_text(self) -> str:
        lines: list[str] = [f"Namespace: {self.namespace}"]

        if self.deployments:
            lines.append("Deployments:")
            for deploy in self.deployments:
                lines.append(f"  Deployment/{deploy.name}")
                for rs in deploy.replica_sets:
                    lines.append(f"    ReplicaSet/{rs.name}")
                    for pod in rs.pods:
                        status = _format_pod_status(pod)
                        lines.append(f"      Pod/{pod.name} ({status})")

        lines.append("Standalone / Unowned Pods:")
        if self.standalone_pods:
            for pod in self.standalone_pods:
                status = _format_pod_status(pod)
                lines.append(f"  Pod/{pod.name} ({status}) [unowned]")
        else:
            lines.append("  (none)")

        lines.append(
            f"Summary: {len(self.deployments)} Deployments, "
            f"{len(self.standalone_pods)} standalone Pods, "
            f"{len(self.unhealthy_pods)} unhealthy Pods"
        )
        return "\n".join(lines)


def _format_pod_status(pod: PodSummary) -> str:
    reason = pod.waiting_reason or pod.phase
    ready_flag = "Ready" if pod.ready else "NotReady"
    return f"{reason}, {ready_flag}, restarts={pod.restarts}"


def _extract_pod_summary(pod: object) -> PodSummary:
    metadata = getattr(pod, "metadata", None)
    status = getattr(pod, "status", None)
    name = getattr(metadata, "name", "<unknown>")
    phase = getattr(status, "phase", "Unknown") or "Unknown"

    container_statuses = getattr(status, "container_statuses", None) or []
    restarts = 0
    ready = True
    waiting_reason: str | None = None

    for cs in container_statuses:
        restarts += int(getattr(cs, "restart_count", 0) or 0)
        if not bool(getattr(cs, "ready", False)):
            ready = False
        state = getattr(cs, "state", None)
        waiting = getattr(state, "waiting", None)
        if waiting and getattr(waiting, "reason", None):
            waiting_reason = waiting.reason

    if not container_statuses and phase != "Running":
        ready = False

    return PodSummary(
        name=name,
        phase=phase,
        ready=ready,
        restarts=restarts,
        waiting_reason=waiting_reason,
    )


def topology_map(
    core_api: CoreV1Api,
    apps_api: AppsV1Api,
    namespace: str,
) -> TopologyMap:
    """Build a namespace topology using true Kubernetes ownerReferences."""
    deployments_resp = apps_api.list_namespaced_deployment(namespace=namespace)
    replica_sets_resp = apps_api.list_namespaced_replica_set(namespace=namespace)
    pods_resp = core_api.list_namespaced_pod(namespace=namespace)

    rs_by_uid: dict[str, ReplicaSetNode] = {}
    rs_owner_deploy_uid: dict[str, str] = {}

    for rs in getattr(replica_sets_resp, "items", None) or []:
        meta = getattr(rs, "metadata", None)
        uid = getattr(meta, "uid", "") or ""
        name = getattr(meta, "name", "<unknown>")
        rs_node = ReplicaSetNode(name=name, uid=uid)
        rs_by_uid[uid] = rs_node

        for owner in getattr(meta, "owner_references", None) or []:
            if getattr(owner, "kind", None) == "Deployment" and getattr(owner, "uid", None):
                rs_owner_deploy_uid[uid] = owner.uid
                break

    deploy_nodes: list[DeploymentNode] = []
    deploy_by_uid: dict[str, DeploymentNode] = {}

    for deploy in getattr(deployments_resp, "items", None) or []:
        meta = getattr(deploy, "metadata", None)
        uid = getattr(meta, "uid", "") or ""
        name = getattr(meta, "name", "<unknown>")
        node = DeploymentNode(name=name, uid=uid)
        deploy_nodes.append(node)
        deploy_by_uid[uid] = node

    for rs_uid, rs_node in rs_by_uid.items():
        deploy_uid = rs_owner_deploy_uid.get(rs_uid)
        if deploy_uid and deploy_uid in deploy_by_uid:
            deploy_by_uid[deploy_uid].replica_sets.append(rs_node)

    standalone_pods: list[PodSummary] = []
    unhealthy_pods: list[str] = []

    for pod in getattr(pods_resp, "items", None) or []:
        meta = getattr(pod, "metadata", None)
        summary = _extract_pod_summary(pod)

        if not summary.ready or summary.waiting_reason in {
            "ImagePullBackOff",
            "ErrImagePull",
            "CrashLoopBackOff",
        }:
            unhealthy_pods.append(summary.name)

        attached_to_rs = False
        for owner in getattr(meta, "owner_references", None) or []:
            if getattr(owner, "kind", None) == "ReplicaSet":
                owner_uid = getattr(owner, "uid", None)
                if owner_uid and owner_uid in rs_by_uid:
                    rs_by_uid[owner_uid].pods.append(summary)
                    attached_to_rs = True
                    break

        if not attached_to_rs:
            standalone_pods.append(summary)

    return TopologyMap(
        namespace=namespace,
        deployments=deploy_nodes,
        standalone_pods=standalone_pods,
        unhealthy_pods=unhealthy_pods,
    )