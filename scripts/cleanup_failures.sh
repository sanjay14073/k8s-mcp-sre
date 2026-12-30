#!/usr/bin/env bash
set -euo pipefail

NS="${1:-mcp-demo}"
kubectl delete namespace "$NS" --ignore-not-found
echo "Cleaned up namespace '$NS'."
