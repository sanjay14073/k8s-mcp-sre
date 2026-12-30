from __future__ import annotations

import re

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(token|api[_-]?key|secret|password|passwd|auth)[=: ]+[A-Za-z0-9._\-+/=]+"), r"\1=[REDACTED]"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"-----BEGIN [A-Z ]+PRIVATE KEY-----.*?-----END [A-Z ]+PRIVATE KEY-----", re.DOTALL), "[REDACTED_PRIVATE_KEY]"),
]


def redact_text(text: str) -> str:
    redacted = text
    for pattern, replacement in _PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def deduplicate_and_redact_logs(raw_logs: str, max_lines: int = 30) -> list[str]:
    seen: dict[str, int] = {}
    order: list[str] = []
    for line in raw_logs.splitlines():
        cleaned = redact_text(line.strip())
        if not cleaned:
            continue
        if cleaned not in seen:
            seen[cleaned] = 1
            order.append(cleaned)
        else:
            seen[cleaned] += 1

    tail = order[-max_lines:]
    return [f"{line} (x{seen[line]})" if seen[line] > 1 else line for line in tail]
