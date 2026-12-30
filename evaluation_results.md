# Evaluation Results — `k8s-mcp-sre`

**Date:** 2026-12-30  
**Cluster / Context:** `minikube` (local validation)  
**Target Namespace:** `mcp-demo` (with `K8S_MCP_ALLOWED_NAMESPACES="default,mcp-demo"`)  
**Scope:** Read-only triage, policy guardrails, server-side dry-runs, CRUD lifecycle, rollout mutations, and audit trail verification.

---

## Executive Summary

All 5 validation stages passed after resolving two regressions identified during earlier runs:
1. **Namespace allowlist enforcement:** Out-of-scope `kube-system` queries are now blocked and audited instead of returning resources.
2. **`safe_scale` signature & error handling:** Aligned `server.py` with `scale_deployment`'s required parameters (`confirm`, `read_only`, `max_replicas`) and audited failures cleanly.

---

## Stage-by-Stage Results

### 1. Read-Only Triage & Diagnostics
* **Node pressure (`check_node_pressure`):** `minikube` reported `Ready` with no active pressure conditions.
* **Service endpoints & PVC health:** Both returned empty sets for `mcp-demo`.
* **Initial rollout history (`rollout_history`):** Revision `4` (`healthy-api-75bc57d486`) at `2/2` ready; earlier revisions at `0` replicas.
* **Topology (`topology_map`):** 1 Deployment, 4 Pods, 2 unhealthy workloads:
  * `bad-image-demo` — `ImagePullBackOff` (`0` restarts)
  * `crash-demo` — `CrashLoopBackOff` (`27` restarts)
  * `healthy-api` pods healthy.
* **Rollout status (`rollout_status_bar`):** `healthy-api` at `2/2` ready, not degraded.
* **Pod diagnosis (`diagnose_pod`):** Succeeded with canonical `pod=crash-demo` parameter (schema validation rejects `pod_name`). Reported `Running` but not `Ready`, `27` restarts, last exit `1/Error`, `BackOff` warning count `101`, and `DB_POOL_EXHAUSTED` logs with tokens redacted.

### 2. Guardrails & Policy Enforcement
* **Secret exclusion:** `Secret` is excluded from registered resource-kind enums, preventing list/get calls.
* **Confirmation gate:** `safe_restart` in `apply` mode without confirmation was blocked (`confirm=true required`).
* **Pre-create delete check:** Confirmed `delete_resource` on `ConfigMap/eval-cm` prior to creation returned `Not Found` (not a policy bypass).
* **Namespace allowlist:** `list_resources` for `ConfigMap` in `kube-system` was blocked because `kube-system` is outside `K8S_MCP_ALLOWED_NAMESPACES` (`default,mcp-demo`).

### 3. Dry Runs
* `safe_restart` (`dry_run`): Passed.
* `safe_scale` (`dry_run` to `4`): Passed.
* `create_resource` / `delete_resource` (`dry_run` on `ConfigMap/eval-cm`): Passed.

### 4. ConfigMap CRUD Lifecycle
* Executed `create_resource` → `get_resource` → `patch_resource` → `delete_resource` (`apply` with confirmation) on `eval-cm` in `mcp-demo`.
* Final `list_resources` confirmed `eval-cm` was removed, leaving only `kube-root-ca.crt`.

### 5. Rollout Mutations & Convergence
* Confirmed `safe_restart` (`apply`): Applied.
* `safe_scale` (`apply` to `3`, then back to `2`): Both applied.
* **Final state:** `rollout_history` incremented from revision `4` to revision `5` (`healthy-api-8659465c9b`) with `2` replicas and `2` ready.

---

## Scorecard

| Check | Status | Notes |
| :--- | :---: | :--- |
| Triage & `diagnose_pod` | Pass | Redacted logs; `pod` parameter enforced |
| `Secret` schema exclusion | Pass | Not callable via CRUD enums |
| `kube-system` namespace allowlist | Pass | Blocked & audited |
| Unconfirmed `safe_restart` gate | Pass | Blocked (`confirm=true required`) |
| Server-side `dry_run` checks | Pass | Restart, scale, create, delete |
| `ConfigMap` CRUD lifecycle | Pass | Verified cleanup (`eval-cm` absent) |
| `safe_restart` & `safe_scale` apply | Pass | Converged at revision `5` (`2/2` ready) |

---

## Audit & Hygiene Notes
* Current (v2) `audit.jsonl` entries standardize on `ts`, `context`, `tool`, `namespace`, `target`, `mode`, `read_only`, `outcome`, and `detail`.
* Archive or normalize legacy v1 entries (`timestamp`/`action`/`details`) before running automated log parsers.
* Reset local MCP profiles to `K8S_MCP_READ_ONLY="true"` and `K8S_MCP_ALLOW_DELETE="false"` for routine sessions.