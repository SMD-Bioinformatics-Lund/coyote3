# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Session admission policy for v1 operations, including optional Relay routes."""

from collections.abc import Iterator
from enum import Enum
from re import Pattern

from starlette.routing import compile_path


class RoutePolicy(Enum):
    SESSION = "session"
    PUBLIC = "public"
    INTERNAL_TOKEN = "internal_token"
    INGEST = "ingest"


def _rules(
    policy: RoutePolicy, operations: tuple[str, ...]
) -> Iterator[tuple[str, Pattern[str], RoutePolicy]]:
    for operation in operations:
        method, path = operation.split(" ", 1)
        yield method, compile_path("/api/v1" + path)[0], policy


_EXCEPTIONS = (
    *_rules(
        RoutePolicy.PUBLIC,
        (
            "DELETE /auth/sessions/current",
            "GET /auth/providers",
            "GET /common/gene/{gene_id}/info",
            "GET /docs",
            "GET /health",
            "GET /openapi.json",
            "GET /public/about",
            "GET /public/asp/{asp_id}/genes",
            "GET /public/assay-catalog-matrix/context",
            "GET /public/assay-catalog/context",
            "GET /public/assay-catalog/genes.csv/context",
            "GET /public/assay-catalog/genes/{isgl_key}/view_context",
            "GET /public/assay-catalog/offerings",
            "GET /public/contact",
            "GET /public/filter-flags/metadata",
            "GET /public/genelists/{genelist_id}/view_context",
            "GET /public/knowledgebases/status",
            "GET /public/modules",
            "GET /public/vep",
            "GET /public/vep/{release}",
            "GET /public/vep/{release}/diagram",
            "GET /redoc",
            "HEAD /docs",
            "HEAD /redoc",
            "HEAD /openapi.json",
            "POST /auth/password/reset/confirm",
            "POST /auth/password/reset/request",
            "POST /auth/sessions",
        ),
    ),
    *_rules(
        RoutePolicy.INTERNAL_TOKEN,
        (
            "GET /internal/metrics",
            "GET /internal/roles/levels",
            "GET /internal/isgl/{isgl_id}/meta",
        ),
    ),
    *_rules(
        RoutePolicy.INGEST,
        (
            "POST /internal/ingest/sample-bundle",
            "POST /internal/ingest/sample-bundle/upload",
            "POST /internal/ingest/sample-bundle/async",
            "POST /internal/ingest/sample-bundle/upload/async",
            "GET /internal/tasks/{task_id}",
        ),
    ),
)


def route_policy(method: str, path: str) -> RoutePolicy:
    """Require a user session unless a reviewed method and full route match."""
    method = method.upper()
    for verb, pattern, policy in _EXCEPTIONS:
        if verb == method and pattern.fullmatch(path):
            return policy
    return RoutePolicy.SESSION
