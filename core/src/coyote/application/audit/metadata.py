# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Common audit-event sanitization helpers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from coyote.domain.common.diagnostics import SENSITIVE_KEY_RE, redact_text


def safe_audit_metadata(value: Any, *, depth: int = 0) -> Any:
    """Return a bounded, redacted copy suitable for durable audit storage."""
    if depth > 4:
        return "[depth-limited]"
    if isinstance(value, dict):
        safe: dict[str, Any] = {}
        for key, item in list(value.items())[:50]:
            key_text = str(key)
            safe[key_text] = (
                "[redacted]"
                if SENSITIVE_KEY_RE.search(key_text)
                else safe_audit_metadata(item, depth=depth + 1)
            )
        return safe
    if isinstance(value, (list, tuple, set)):
        return [safe_audit_metadata(item, depth=depth + 1) for item in list(value)[:50]]
    if isinstance(value, str):
        return redact_text(value)[:1000]
    if value is None or isinstance(value, (bool, int, float, datetime)):
        return value
    return redact_text(str(value))[:1000]


def event_class(category: str, resource: str | None, event_type: str) -> str:
    """Classify recorder events independently of their configured retention lifetime."""
    if category in {"security", "authentication", "authorization"} or resource in {
        "user",
        "role",
        "permission",
        "service_token",
        "api_session",
    }:
        return "security"
    if category == "request" or event_type.startswith(("ingest.attempt.", "maintenance.")):
        return "operational"
    if category in {"clinical", "clinical_reporting"} or resource in {
        "sample",
        "variant",
        "finding",
        "report",
        "assay",
        "asp",
        "aspc",
        "assay_group",
        "diagnosis",
        "assay_diagnosis",
        "genelist",
        "clinical_rule_set",
        "query_rule",
        "knowledgebase",
    }:
        return "clinical_traceability"
    return "operational"
