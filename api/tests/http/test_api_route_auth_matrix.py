"""Require a reviewed access boundary for every registered v1 operation."""

from __future__ import annotations

import inspect

from coyote_api.app.deps.application import get_internal_references
from coyote_api.app.main import app
from coyote_api.interfaces.http.v1.operations.internal import get_prometheus_metrics_internal
from coyote_api.security.access import (
    require_access,
    require_ingest_job_access,
    require_sample_ingest_access,
)
from coyote_api.security.route_policy import RoutePolicy, route_policy
from fastapi.routing import APIRoute, iter_route_contexts

# A new unauthenticated method requires review even under /public or /internal.
_PUBLIC = {
    "GET /health",
    "GET /auth/providers",
    "POST /auth/sessions",
    "DELETE /auth/sessions/current",
    "POST /auth/password/reset/request",
    "POST /auth/password/reset/confirm",
    "GET /common/gene/{gene_id}/info",
    "GET /public/contact",
    "GET /public/modules",
    "GET /public/about",
    "GET /public/knowledgebases/status",
    "GET /public/filter-flags/metadata",
    "GET /public/vep",
    "GET /public/vep/{release}",
    "GET /public/vep/{release}/diagram",
    "GET /public/genelists/{genelist_id}/view_context",
    "GET /public/asp/{asp_id}/genes",
    "GET /public/assay-catalog/genes/{isgl_key}/view_context",
    "GET /public/assay-catalog-matrix/context",
    "GET /public/assay-catalog/offerings",
    "GET /public/assay-catalog/context",
    "GET /public/assay-catalog/genes.csv/context",
}

# These operations use self-service, recipient, dynamic resource, administrative
# role or dashboard scope checks after authenticating the session.
_SESSION = {
    "GET /auth/personal-tokens",
    "GET /auth/personal-tokens/options",
    "POST /auth/personal-tokens",
    "DELETE /auth/personal-tokens/{token_id}",
    "GET /auth/whoami",
    "GET /auth/session",
    "PATCH /auth/profile",
    "PATCH /users/me/ui-settings",
    "POST /auth/password/change",
    "POST /client-errors",
    "POST /editing/{kind}/{identity}/{action}",
    "POST /resources/read/{resource}/query",
    "POST /admin/installation/data",
    "GET /admin/references/plan",
    "POST /admin/references/apply",
    "GET /knowledgebases/cosmic/cancer-gene-census/summary",
    "GET /knowledgebases/statistics",
    "GET /dashboard/metrics/samples",
    "GET /dashboard/metrics/findings",
    "GET /dashboard/metrics/top-tiered-genes",
    "GET /dashboard/metrics/panels",
    "GET /dashboard/metrics/clinical-configuration",
    "GET /dashboard/metrics/resources",
    "POST /dashboard/metrics/refresh",
    "GET /notifications",
    "GET /notifications/events",
    "PATCH /notifications/read-all",
    "PATCH /notifications/{notification_id}/read",
    "PATCH /notifications/{notification_id}/unread",
    "PATCH /notifications/{notification_id}/dismiss",
    "DELETE /notifications",
    "DELETE /notifications/{notification_id}",
}


def test_every_registered_operation_has_a_reviewed_access_boundary():
    guard_code = require_access().__code__
    operations = set()
    for route in iter_route_contexts(app.routes):
        assert route.path.startswith("/api/v1/"), route.path
        if not isinstance(route.original_route, APIRoute):
            assert route.path in {"/api/v1/docs", "/api/v1/redoc", "/api/v1/openapi.json"}
            assert all(
                route_policy(method, route.path) is RoutePolicy.PUBLIC for method in route.methods
            )
            continue
        dependencies = list(route.dependant.dependencies)
        calls = set()
        while dependencies:
            dependency = dependencies.pop()
            calls.add(dependency.call)
            dependencies.extend(dependency.dependencies)
        permissions = {
            inspect.getclosurevars(call).nonlocals["permission"]
            for call in calls
            if getattr(call, "__code__", None) is guard_code
        }
        for method in route.methods:
            operation = f"{method} {route.path.removeprefix('/api/v1')}"
            operations.add(operation)
            policy = route_policy(method, route.path)
            assert (policy is RoutePolicy.PUBLIC) == (operation in _PUBLIC), operation
            if any(permissions):
                assert policy is RoutePolicy.SESSION, operation
            if operation in _PUBLIC or any(permissions):
                continue
            if operation in _SESSION:
                assert None in permissions, operation
            elif operation in {"GET /internal/roles/levels", "GET /internal/isgl/{isgl_id}/meta"}:
                assert get_internal_references in calls, operation
            elif operation == "GET /internal/metrics":
                assert route.endpoint is get_prometheus_metrics_internal, operation
            elif operation == "GET /internal/tasks/{task_id}":
                assert require_ingest_job_access in calls, operation
            elif operation in {
                "POST /internal/ingest/sample-bundle",
                "POST /internal/ingest/sample-bundle/upload",
                "POST /internal/ingest/sample-bundle/async",
                "POST /internal/ingest/sample-bundle/upload/async",
            }:
                assert require_sample_ingest_access in calls, operation
            else:
                raise AssertionError(f"No reviewed access boundary for {operation}")
    assert "GET /samples" in operations


def test_unlisted_routes_and_methods_require_sessions():
    assert route_policy("GET", "/api/v1/internal/new") is RoutePolicy.SESSION
    assert route_policy("POST", "/api/v1/public/contact") is RoutePolicy.SESSION
    assert route_policy("GET", "/api/v1/internal/tasks/a/b") is RoutePolicy.SESSION
    assert route_policy("GET", "/api/v1/internal/tasks/job") is RoutePolicy.INGEST
