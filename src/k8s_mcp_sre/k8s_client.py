from __future__ import annotations

from dataclasses import dataclass

from kubernetes import client, config
from kubernetes.config.config_exception import ConfigException


@dataclass
class K8sClients:
    core: client.CoreV1Api
    apps: client.AppsV1Api
    context: str | None


def load_k8s_clients(timeout_s: float = 15.0) -> K8sClients:
    context_name: str | None = None
    try:
        _, active = config.list_kube_config_contexts()
        if active:
            context_name = active.get("name")
        config.load_kube_config()
    except ConfigException:
        config.load_incluster_config()
        context_name = "in-cluster"

    cfg = client.Configuration.get_default_copy()
    cfg.retries = 0
    api_client = client.ApiClient(configuration=cfg)
    core = client.CoreV1Api(api_client)
    apps = client.AppsV1Api(api_client)
    pool_kw = core.api_client.rest_client.pool_manager.connection_pool_kw
    pool_kw["timeout"] = timeout_s
    return K8sClients(core=core, apps=apps, context=context_name)