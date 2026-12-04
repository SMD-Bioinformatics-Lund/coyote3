# API versioning and compatibility

Coyote4 publishes supported client routes under `/api/v1`. The OpenAPI schema
is the authoritative list of supported external routes. Hidden health and
internal integration routes are operational contracts and are not client APIs.

The `v1` prefix is the HTTP compatibility generation. It is separate from the
application/UI, Coyote Core, Coyote pyClient and DNA/RNA report-template releases.
See [Version identities](../core/compatibility.md#version-identities) for all five
release versions, their current values and the files that own them.

## Compatibility policy

Within `v1`, releases may add endpoints, optional request fields, response
fields, and enum values. Existing fields do not change meaning or type without
a new major API prefix. Clients must ignore response fields they do not use and
must not assume enums are permanently closed unless the contract says so.

An incompatible change follows this process:

1. Mark the route or field deprecated in OpenAPI and release notes.
2. Keep it functional for at least one published application release cycle.
3. Publish its replacement and migration instructions.
4. Remove it only in a new API major version, such as `/api/v2`.

Security fixes may shorten this period when retaining behavior would expose
clinical data or administrative capabilities. Such changes are called out in
the security and release documentation.

Python package organization is not part of the HTTP compatibility contract.
Router modules may move while URLs, permissions, and response contracts remain
stable.

## Runtime baseline

The modern API image uses Python 3.14.10 on Alpine 3.24. The editable development
image uses Python 3.14.10 on Bookworm. The standalone Relay watcher uses Python
3.12 on Alpine 3.24. Each production base is pinned by digest.
Legacy Compose selects Python 3.12 on Bullseye through a separate legacy Dockerfile
for the old deployment host; see [legacy build images](../deployment/containers-and-reverse-proxy.md#legacy-build-images).
The `PYTHON_BASE_IMAGE` override must support the package manager and native
libraries used by the selected Dockerfile. Shared scripts and
security tooling retain Python 3.12-compatible syntax; this compatibility target
is separate from the container runtime. Changes to the runtime image require the
application dependency, quality, and ingest checks.
