#!/usr/bin/env bash
set -euo pipefail

NS="${1:-mcp-demo}"
kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -

kubectl -n "$NS" create deployment healthy-api --image=nginx:alpine --replicas=2 --dry-run=client -o yaml | kubectl apply -f -

kubectl -n "$NS" run crash-demo --image=busybox:1.36 --restart=Always --dry-run=client -o yaml -- \
  sh -c "echo 'ERROR: DB_POOL_EXHAUSTED token=secret_xyz_123'; sleep 1; exit 1" | kubectl apply -f -

kubectl -n "$NS" run bad-image-demo --image=nginx:nonexistent-tag-999 --dry-run=client -o yaml | kubectl apply -f -

echo "Seeded failure workloads in namespace '$NS'."
