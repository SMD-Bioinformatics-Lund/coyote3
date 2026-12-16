# Frontend configuration

Vite reads presentation and development-proxy settings from its process environment.

| Setting | Purpose |
| --- | --- |
| `COYOTE4_API_INTERNAL_URL` | Development proxy target; default `http://api:8001` |
| `SCRIPT_NAME` | Optional public mount prefix |
| `PUBLIC_BASE_URL` | Public URL used for hostname-related development settings |
| `ORGANIZATION_NAME` | Displayed organization; default `Coyote4` |
| `LOCAL_TIME_ZONE` / `TZ` | Display timezone selection; otherwise UTC |
| `ENV_NAME` | Environment label; otherwise development |
| `GENS_URI`, `IGV_URI`, `IGV_DATA_ROOT` | Optional integration locations |

Requests under the mounted `/api` path are forwarded to the configured proxy
target. The proxy strips the mount prefix when needed. Configure the URL for the
environment where Vite actually runs; a container hostname is not automatically
resolvable from a host process.

Application version comes from the root `release.toml`. These inputs are used
during development startup or production build; changing them requires restarting
the development server or rebuilding the static application.

Browser-visible configuration must not contain database credentials, signing
secrets or private service tokens. Authentication and permission policy belong
to the API.

## Installable web app and updates

The manifest resolves the launch URL, scope and icons relative to its own
directory. Vite links it under the configured base path. The web app remains
online only. It registers no service worker and adds no offline data store.

Static builds include a fingerprint of the generated HTML and its hashed asset
URLs in both the page and `build.json`. Deploy these files together. While the
main layout is visible it checks the marker every five minutes, on reconnect
and when returning to a stale view. A changed fingerprint offers a manual reload,
including after a rebuild with the same version. Failed checks are ignored.
The development server uses Vite hot updates instead.
