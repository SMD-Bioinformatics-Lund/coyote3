# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Shared error presentation for API, worker and operator boundaries."""

import json
import re
from collections.abc import Mapping, Sequence
from email.utils import format_datetime, parsedate_to_datetime
from gzip import BadGzipFile
from http import HTTPStatus
from importlib.resources import files
from typing import Any, TypedDict

from pydantic import ValidationError

from coyote.contracts.manifests import manifest_syntax_message
from coyote.domain.common.diagnostics import redact_diagnostics, redact_text
from coyote.domain.exceptions import AppError


class StatusRule(TypedDict):
    code: str
    message: str
    hint: str


class ErrorPolicy(TypedDict):
    statuses: dict[str, StatusRule]
    readHint: str
    writeHint: str
    disabled: str
    unknownHint: str
    protectedStatuses: list[int]
    privateTextPattern: str
    responseMediaTypes: list[str]
    maxResponseCharacters: int
    excerptCharacters: int
    reasonFields: list[str]
    responseCategories: list[str]


# Packaged with Core and exported with the HTTP contract for offline browser use.
ERROR_POLICY: ErrorPolicy = json.loads(
    files("coyote.config").joinpath("error_policy.json").read_text(encoding="utf-8")
)
_PRIVATE_TEXT = re.compile(ERROR_POLICY["privateTextPattern"], re.IGNORECASE)


def recovery_hint(status: int, *, read_only: bool, category: str | None = None) -> str:
    """Choose recovery guidance for the operation independently of the caller."""
    if status == 503 and category == "module_disabled":
        return ERROR_POLICY["disabled"]
    if status >= 500 or status == 408:
        return ERROR_POLICY["readHint"] if read_only else ERROR_POLICY["writeHint"]
    rule = ERROR_POLICY["statuses"].get(str(status))
    return rule["hint"] if rule else ERROR_POLICY["unknownHint"]


def error_payload(
    status: int,
    reference: str,
    *,
    error: str | None = None,
    details: object = None,
    category: str | None = None,
    hint: str | None = None,
    read_only: bool = False,
) -> dict[str, Any]:
    """Build the public error envelope, keeping private server diagnostics in logs."""
    rule = ERROR_POLICY["statuses"].get(str(status))
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Request failed"
    if category in ERROR_POLICY["responseCategories"]:
        details = (
            None
            if status in ERROR_POLICY["protectedStatuses"]
            else response_excerpt(details) or None
        )
    elif status >= 500:
        details = None
    return redact_diagnostics(
        {
            "status": status,
            "code": rule["code"] if rule else "request_failed",
            "error": title if status >= 500 else (error or title),
            "details": details,
            "category": category,
            "request_id": reference,
            "hint": hint
            if hint and status < 500
            else recovery_hint(status, read_only=read_only, category=category),
        }
    )


def response_excerpt(text: object, *, content_type: str = "") -> str:
    """Return a short text diagnostic, excluding structured payloads, markup and traces."""
    media = content_type.partition(";")[0].strip().lower()
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > ERROR_POLICY["maxResponseCharacters"]
    ):
        return ""
    if media not in ERROR_POLICY["responseMediaTypes"]:
        return ""
    if _PRIVATE_TEXT.search(text):
        return ""
    return diagnostic_line(text, ERROR_POLICY["excerptCharacters"])


def response_reason(body: Mapping[str, Any]) -> str | None:
    """Select the peer's public diagnostic field without serializing the rest of the response."""
    for field in ERROR_POLICY["reasonFields"]:
        value = body.get(field)
        if isinstance(value, str) and value.strip():
            return value
    return None


def public_http_error(status: int, detail: object) -> AppError:
    """Translate an intentional protocol failure, preserving permitted diagnostic fields."""
    data = detail if isinstance(detail, dict) else {}
    message = data.get("error") or data.get("message") or data.get("title")
    issues = field_issues(detail) if isinstance(detail, list) else data.get("details")
    category = data.get("category")
    if 400 <= status <= 599 and str(status) not in ERROR_POLICY["statuses"] and not category:
        category = "http_response"
        issues = response_reason(data) if isinstance(detail, dict) else detail
        message = None
    elif not message and isinstance(detail, str):
        message = detail
    return AppError(status, message or "", issues, category=category, hint=data.get("hint"))


def upstream_error(status: int, operation: str, text: str, *, content_type: str) -> AppError:
    """Preserve a peer's public diagnostic while dropping its documents and transport metadata."""
    detail: object = text
    if len(text) <= ERROR_POLICY["maxResponseCharacters"]:
        try:
            body = json.loads(text)
        except ValueError:
            pass
        else:
            if isinstance(body, dict):
                detail = response_reason(body)
            else:
                detail = body
    excerpt = (
        ""
        if status in ERROR_POLICY["protectedStatuses"]
        else response_excerpt(detail, content_type=content_type)
    )
    return AppError(status, operation, details=excerpt or None, category="upstream_response")


def diagnostic_line(value: object, limit: int = 450) -> str:
    """Return bounded, printable diagnostic text without terminal controls or credentials."""
    if not isinstance(value, str):
        return ""
    text = " ".join("".join(c if c.isprintable() else " " for c in redact_text(value)).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def field_issues(issues: Sequence[object], limit: int = 8) -> str:
    """Render field/message pairs and the number omitted, excluding raw inputs and context."""
    descriptions = []
    for issue in issues[:limit]:
        if not isinstance(issue, Mapping):
            continue
        location = issue.get("loc") or issue.get("location") or ()
        field = diagnostic_line(issue.get("field"), 100)
        if not field and isinstance(location, (list, tuple)):
            field = diagnostic_line(
                ".".join(str(x) for x in location if isinstance(x, (str, int))), 100
            )
        message = diagnostic_line(issue.get("message") or issue.get("msg"), 180)
        if message:
            descriptions.append(f"{field}: {message}" if field else message)
    if len(issues) > limit:
        descriptions.append(f"{len(issues) - limit} more field issues")
    return "; ".join(descriptions)


def response_failure(
    operation: str,
    status: int,
    payload: object,
    *,
    reference: str = "",
    retry_after: str = "",
    read_only: bool = False,
    authentication: bool = False,
    content_type: str = "",
) -> str:
    """Explain an HTTP failure using public envelope fields and verified protocol metadata."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            pass
    body = payload if isinstance(payload, dict) else {}
    nested = body.get("detail")
    data = nested if isinstance(nested, dict) else body
    rule = ERROR_POLICY["statuses"].get(str(status))
    default_hint = recovery_hint(status, read_only=read_only, category=data.get("category"))
    fallback = rule["message"] if rule else "Request failed"
    safe_text = ""
    response_category = data.get("category") in ERROR_POLICY["responseCategories"]
    problem_response = content_type.partition(";")[0].strip().lower() == "application/problem+json"
    if (
        400 <= status <= 599
        and not authentication
        and status not in ERROR_POLICY["protectedStatuses"]
    ):
        if response_category:
            candidate = data.get("details")
        elif isinstance(payload, str):
            candidate = payload
        elif not rule or problem_response:
            candidate = response_reason(data)
        elif status < 500:
            candidate = data.get("reason") or data.get("error_description")
        else:
            candidate = None
        safe_text = response_excerpt(candidate, content_type=content_type)
    reason, detail, hint = fallback, safe_text, default_hint
    if rule and 400 <= status < 500 and status != 401 and not problem_response:
        reason = (
            diagnostic_line(data.get("error") or data.get("message") or data.get("title") or nested)
            or fallback
        )
        issues = data.get("details", nested)
        if isinstance(issues, dict):
            issues = issues.get("issues")
        if not response_category:
            detail = (
                field_issues(issues)
                if isinstance(issues, list)
                else diagnostic_line(data.get("details")) or safe_text
            )
        hint = diagnostic_line(data.get("hint")) or default_hint
    if detail == reason:
        detail = ""
    if retry_after:
        valid = re.fullmatch(r"[0-9]{1,10}", retry_after)
        if valid:
            hint += f" Retry after {retry_after} seconds."
        elif len(retry_after) <= 64 and retry_after.isprintable():
            try:
                date = parsedate_to_datetime(retry_after)
            except (TypeError, ValueError, OverflowError):
                pass
            else:
                hint += f" Retry after {format_datetime(date)}."
    identifier = reference or body.get("request_id")
    ref = (
        f"Reference: {identifier}"
        if isinstance(identifier, str) and re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", identifier)
        else ""
    )
    status_label = f"HTTP {status}" if 100 <= status <= 599 else "no valid HTTP status"
    sentences = [f"{operation} ({status_label}): {reason}", detail, hint.strip()]
    parts = [s if s.endswith((".", "!", "?")) else f"{s}." for s in sentences if s]
    return " ".join(filter(None, (*parts, ref)))


class UnreadableIngestInput(FileNotFoundError):
    """Identify unreadable manifest fields by their schema labels without disclosing paths."""

    def __init__(self, *fields: str) -> None:
        super().__init__(
            f"Declared ingest files are not readable: {', '.join(fields)}. Check the manifest paths and mounted input directories."
        )


def ingest_failure_message(exc: Exception, *, retryable: bool = False) -> str:
    """Expose validation explanations without serializing internal exception details.

    Args:
        exc: Failure raised during validation, input access or execution.
        retryable: Whether to return the generic temporary-failure explanation.

    Returns:
        Bounded validation text or a generic operational error. Pydantic input values
        and internal errors are excluded; filesystem failures omit private paths.
    """
    if retryable:
        return "Temporary service failure. Check the existing job for its next attempt before submitting another."
    if isinstance(exc, ValidationError):
        return field_issues(
            exc.errors(include_input=False, include_context=False, include_url=False)
        )
    syntax: str | None = manifest_syntax_message(exc)
    if syntax:
        return syntax
    if isinstance(exc, json.JSONDecodeError):
        return f"Invalid JSON at line {exc.lineno}, column {exc.colno}. Check the input syntax."
    if isinstance(exc, UnicodeDecodeError):
        return "Input text is not valid UTF-8. Check the manifest or collection file encoding."
    if isinstance(exc, (BadGzipFile, EOFError)):
        return "The compressed input is invalid or incomplete. Check the source file before submitting it again."
    if isinstance(exc, UnreadableIngestInput):
        return diagnostic_line(str(exc))
    if isinstance(exc, FileNotFoundError):
        return "A declared ingest file is missing or unreadable. Check the manifest paths and mounted input directories."
    if isinstance(exc, PermissionError):
        return "Permission denied accessing ingest storage. Check application UID/GID and directory permissions."
    if isinstance(exc, OSError):
        return "Unable to access ingest storage. Check the input and destination storage before resubmitting."
    if isinstance(exc, AppError) and exc.status_code < 500:
        return diagnostic_line(" ".join(filter(None, (exc.message, exc.hint))))
    if isinstance(exc, ValueError):
        return diagnostic_line(str(exc)) or "Ingest validation failed. Check the manifest fields."
    return "Ingest write failed. Use the job or request reference to check its status before resubmitting."
