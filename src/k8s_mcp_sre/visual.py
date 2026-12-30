from __future__ import annotations


def render_topology_graph(
    namespace: str,
    deployments: list[str],
    pods: list[tuple[str, str, int, str | None]],
) -> str:
    lines = [f"Namespace: {namespace}"]
    if deployments:
        for d_idx, dep in enumerate(deployments):
            d_branch = "└─" if d_idx == len(deployments) - 1 else "├─"
            lines.append(f"  {d_branch} Deployment/{dep}")
    else:
        lines.append("  └─ (no Deployments)")

    if not pods:
        lines.append("       └─ (no Pods)")
        return "\n".join(lines)

    for idx, (pod_name, phase, restarts, waiting_reason) in enumerate(pods):
        branch = "└─" if idx == len(pods) - 1 else "├─"
        if waiting_reason:
            badge = f"ALERT: {waiting_reason} (restarts={restarts})"
        elif phase == "Running" and restarts == 0:
            badge = "OK"
        else:
            badge = f"{phase} (restarts={restarts})"
        lines.append(f"       {branch} Pod/{pod_name}  [{badge}]")
    return "\n".join(lines)


def render_rollout_bars(
    namespace: str,
    rows: list[tuple[str, int, int, int]],
) -> str:
    if not rows:
        return f"No Deployments found in namespace '{namespace}'."
    width = 14
    lines = [f"Rollout Readiness — {namespace}", "-" * 48]
    for name, ready, desired, unavailable in rows:
        denom = max(desired, 1)
        filled = min(width, max(0, round((ready / denom) * width)))
        bar = "█" * filled + "░" * (width - filled)
        flag = f"  [degraded: -{unavailable}]" if unavailable > 0 else "  [OK]"
        lines.append(f"{name:<22} [{bar}] {ready}/{desired}{flag}")
    return "\n".join(lines)
