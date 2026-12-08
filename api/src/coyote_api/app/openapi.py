# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""OpenAPI schema customization helpers."""

from __future__ import annotations

from coyote.application.errors import ERROR_POLICY
from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from coyote_api.contracts.http import ApiErrorPayload
from coyote_api.interfaces.http.tags import OPENAPI_TAG_GROUPS, TAG_INGESTION
from coyote_api.security.access import get_api_session_cookie_name, is_public_api_path
from coyote_api.security.route_policy import RoutePolicy, route_policy

_PROTECTED_OPENAPI_EXACT = {
    "/api/v1/auth/session",
    "/api/v1/auth/whoami",
}

MACHINE_INGEST_PATHS = {
    "/api/v1/internal/ingest/sample-bundle",
    "/api/v1/internal/ingest/sample-bundle/upload",
}


def apply_openapi_security_schema(app: FastAPI) -> dict:
    """Apply the standard authentication schema to OpenAPI output.

    Args:
        app: FastAPI application whose OpenAPI schema should be customized.

    Returns:
        The application OpenAPI schema with security schemes and auth responses
        applied to protected endpoints.
    """
    if app.openapi_schema:
        return app.openapi_schema

    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
        tags=app.openapi_tags,
        servers=app.servers,
    )
    used_tags = {
        tag
        for operations in schema.get("paths", {}).values()
        for method, operation in operations.items()
        if method.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}
        for tag in operation.get("tags", [])
    }
    schema["tags"] = [tag for tag in schema.get("tags", []) if tag["name"] in used_tags]
    schema["x-tagGroups"] = [
        {**group, "tags": [tag for tag in group["tags"] if tag in used_tags]}
        for group in OPENAPI_TAG_GROUPS
        if any(tag in used_tags for tag in group["tags"])
    ]
    schema["x-coyote-error-policy"] = ERROR_POLICY
    components = schema.setdefault("components", {})
    components.setdefault("schemas", {})["ApiErrorPayload"] = ApiErrorPayload.model_json_schema()
    security_schemes = components.setdefault("securitySchemes", {})
    security_schemes["ApiSessionCookie"] = {
        "type": "apiKey",
        "in": "cookie",
        "name": get_api_session_cookie_name(),
        "description": "Browser-managed session cookie. Mutations require X-CSRF-Token.",
    }
    security_schemes["BearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "opaque",
        "description": (
            "Opaque API session token, limited by the user's permissions. Managed service "
            "and personal tokens are accepted only by selected sample-ingestion and token-owned job-status routes."
        ),
    }
    for name, header, description in (
        (
            "IngestToken",
            "X-Coyote-Ingest-Token",
            "Legacy expiring token for synchronous ingestion when enabled by the deployment.",
        ),
        (
            "InternalToken",
            "X-Coyote-Internal-Token",
            "Internal operations secret. Use scoped managed bearer credentials for new ingestion clients.",
        ),
    ):
        security_schemes[name] = {
            "type": "apiKey",
            "in": "header",
            "name": header,
            "description": description,
        }

    for path, operations in schema.get("paths", {}).items():
        for method, operation in operations.items():
            if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                continue
            if path.startswith("/api/v1/") and (
                not is_public_api_path(path, method)
                or path in _PROTECTED_OPENAPI_EXACT
                or TAG_INGESTION in operation.get("tags", [])
            ):
                operation["security"] = [{"ApiSessionCookie": []}, {"BearerAuth": []}]
                if path in MACHINE_INGEST_PATHS:
                    operation["security"] += [{"IngestToken": []}, {"InternalToken": []}]
                if route_policy(method, path) is RoutePolicy.INTERNAL_TOKEN:
                    operation["security"] = [{"InternalToken": []}]
                responses = operation.setdefault("responses", {})
                responses.setdefault("401", {"description": "Unauthorized"})
                responses.setdefault("403", {"description": "Forbidden"})
            elif path == "/api/v1/auth/sessions/current" and method.upper() == "DELETE":
                # Logout also succeeds without a session. Advertise optional credentials
                # so API explorers send the bearer token whose session should be deleted.
                operation["security"] = [{"ApiSessionCookie": []}, {"BearerAuth": []}, {}]

            responses = operation.setdefault("responses", {})
            for status in (429, 500, 503):
                responses.setdefault(
                    str(status), {"description": ERROR_POLICY["statuses"][str(status)]["hint"]}
                )
            for status, response in responses.items():
                if not str(status).isdigit() or int(status) < 400:
                    continue
                response.setdefault("headers", {})["X-Request-ID"] = {
                    "description": "Support reference shared with API logs and audit events.",
                    "schema": {"type": "string"},
                }
                if status in {"429", "503"}:
                    response["headers"]["Retry-After"] = {
                        "description": "Optional retry delay in seconds or an HTTP date.",
                        "schema": {"type": "string"},
                    }
                response.setdefault("content", {})["application/json"] = {
                    "schema": {"$ref": "#/components/schemas/ApiErrorPayload"},
                }

    app.openapi_schema = schema
    return app.openapi_schema
