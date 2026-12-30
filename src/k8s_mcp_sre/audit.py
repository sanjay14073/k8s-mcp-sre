from __future__ import annotations

import datetime as dt
import json
import pathlib
import threading
from typing import Any

_LOCK = threading.Lock()


def record_audit_event(
    audit_log_path: str | None,
    tool: str,
    namespace: str,
    action: str,
    outcome: str,
    details: dict[str, Any] | None = None,
) -> None:
    if not audit_log_path:
        return
    entry = {
        "timestamp": dt.datetime.now(dt.UTC).isoformat(),
        "tool": tool,
        "namespace": namespace,
        "action": action,
        "outcome": outcome,
        "details": details or {},
    }
    path = pathlib.Path(audit_log_path)
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, separators=(",", ":")) + "\n")