#!/bin/sh
set -eu

output_path="${COYOTE4_NGINX_OUTPUT_PATH:-/etc/nginx/conf.d/default.conf}"
frontend_upstream="${COYOTE4_NGINX_FRONTEND_UPSTREAM:?COYOTE4_NGINX_FRONTEND_UPSTREAM is required}"
api_upstream="${COYOTE4_NGINX_API_UPSTREAM:?COYOTE4_NGINX_API_UPSTREAM is required}"
docs_upstream="${COYOTE4_NGINX_DOCS_UPSTREAM:?COYOTE4_NGINX_DOCS_UPSTREAM is required}"
public_scheme="${COYOTE4_NGINX_PUBLIC_SCHEME:-http}"
syslog_target="${COYOTE4_SYSLOG_TARGET:-monitor:5514}"
listen_address="${COYOTE4_NGINX_LISTEN:-8088}"
resolver_address="${COYOTE4_NGINX_RESOLVER:-127.0.0.11}"
error_page_path="${COYOTE4_NGINX_ERROR_PAGE:-/etc/nginx/error-pages/unavailable.html}"
case "$public_scheme" in
  http|https) ;;
  *) printf '%s\n' 'COYOTE4_NGINX_PUBLIC_SCHEME must be http or https' >&2; exit 1 ;;
esac

case "${ENV_NAME:-}" in
  prod|production)
    [ "$public_scheme" = https ] || { echo 'Production requires COYOTE4_NGINX_PUBLIC_SCHEME=https at the TLS terminator' >&2; exit 1; }
    ;;
esac

ordinary_limit=${API_BODY_LIMIT_BYTES:-16777216}
ingest_limit=${API_INGEST_BODY_LIMIT_BYTES:-209715200}
for size in "$ordinary_limit" "$ingest_limit"; do
  case "$size" in *[!0-9]*|'') echo 'Request body limits must be positive byte counts' >&2; exit 1;; esac
  [ "$size" -gt 0 ] || { echo 'Request body limits must be positive byte counts' >&2; exit 1; }
done
script_name="${SCRIPT_NAME:-}"
case "$script_name" in
  "")
    ;;
  /*)
    ;;
  *)
    script_name="/$script_name"
    ;;
esac

while [ "$script_name" != "/" ] && [ "${script_name%/}" != "$script_name" ]; do
  script_name="${script_name%/}"
done

# A location defining any proxy header replaces all inherited proxy headers.
proxy_identity_headers() {
  cat <<EOF
    proxy_set_header Host \$host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$remote_addr;
    proxy_set_header X-Forwarded-Proto \$forwarded_proto;
EOF
}

# Static React builds use bundled scripts. Vite development injects its refresh preamble.
app_scripts="'self'"
case "${ENV_NAME:-}" in dev|development) app_scripts="'self' 'unsafe-inline'";; esac
prefix=${script_name%/}

trusted_edge_config() {
  peers=${COYOTE4_NGINX_TRUSTED_PROXIES:-}
  [ -n "$peers" ] || return 0
  case "$peers" in ,*|*,|*,,*|*[!0-9a-fA-F:.,/]*) return 1;; esac
  for peer in $(printf '%s' "$peers" | tr ',' ' '); do
    address=${peer%%/*}
    case "$address" in
      *:*) max_bits=128 ;;  # Nginx parses the IPv6 literal when loading the config.
      *)
        max_bits=32
        # set_real_ip_from also accepts DNS names. Require a numeric IPv4 literal.
        printf '%s\n' "$address" | awk -F. '
          NF != 4 { exit 1 }
          { for (i=1; i<=4; i++) if ($i !~ /^(0|[1-9][0-9]?[0-9]?)$/ || $i+0 > 255) exit 1 }
        ' || return 1
        ;;
    esac
    if [ "$address" != "$peer" ]; then
      bits=${peer#*/}
      case "$bits" in ''|0*|*[!0-9]*|????*) return 1;; esac
      [ "$bits" -le "$max_bits" ] || return 1
    fi
    printf '    set_real_ip_from %s;\n' "$peer"
  done
  printf '%s\n' '    real_ip_header X-Forwarded-For;' '    real_ip_recursive on;'
}
edge_config=$(trusted_edge_config) || { echo 'Invalid COYOTE4_NGINX_TRUSTED_PROXIES' >&2; exit 1; }

cat >"$output_path" <<EOF
log_format coyote_access '\$remote_addr \$request_method \$status \$body_bytes_sent \$request_time \$upstream_http_x_request_id';
map \$upstream_http_content_security_policy \$coyote4_docs_sources {
    default "'self'";
    "~'nonce-(?<coyote4_nonce>[A-Za-z0-9_-]+)'" "'self' 'nonce-\$coyote4_nonce' https://cdn.jsdelivr.net";
}
map \$request_uri \$coyote4_script_sources {
    default "${app_scripts}";
    ~^(${prefix})?/api/v1/(docs|redoc)(/|[?]|\$) \$coyote4_docs_sources;
    ~^(${prefix})?/docs-site(/|[?]|\$) "'self'";
}
map \$uri \$coyote4_docs_asset_origin {
    default "";
    ~^(${prefix})?/api/v1/(docs|redoc)/?\$ "https://cdn.jsdelivr.net";
}
map \$uri \$coyote4_error_cache_control {
    default "";
    /_coyote4_unavailable.html "no-store";
}
server {
    access_log syslog:server=${syslog_target},tag=proxy,severity=info coyote_access;
    error_log syslog:server=${syslog_target},tag=proxy error;
    listen ${listen_address};
    server_name _;
${edge_config}
    absolute_redirect off;
    port_in_redirect off;
    server_name_in_redirect off;

    # Resolve Docker service names at request time so a deliberate upstream
    # recreate cannot leave Nginx pinned to an obsolete container IP address.
    resolver ${resolver_address} valid=10s ipv6=off;
    resolver_timeout 5s;
    set \$frontend_target "${frontend_upstream}";
    set \$api_target "${api_upstream}";
    set \$docs_target "${docs_upstream}";

    client_max_body_size ${ordinary_limit};
    client_header_timeout 15s;
    client_body_timeout 60s;
    send_timeout 120s;
    proxy_connect_timeout 10s;

    # Apply browser security policy at the public reverse proxy so it covers
    # the React shell, static assets, documentation, and API responses.
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=(), usb=()" always;
    add_header Content-Security-Policy "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'; script-src \$coyote4_script_sources; style-src 'self' 'unsafe-inline' \$coyote4_docs_asset_origin; img-src 'self' data: blob:; font-src 'self' data: \$coyote4_docs_asset_origin; connect-src 'self'; worker-src 'self' blob:; frame-src 'self' blob:" always;
    add_header Cache-Control \$coyote4_error_cache_control always;

    set \$forwarded_proto "${public_scheme}";
    set \$strict_transport_security "";
    if (\$forwarded_proto = "https") {
        set \$strict_transport_security "max-age=31536000; includeSubDomains";
    }
    add_header Strict-Transport-Security \$strict_transport_security always;

    proxy_http_version 1.1;
    proxy_read_timeout 120s;

    location = /api/v1/internal/metrics { return 404; }

    # Local and self-contained: available even when every upstream is down.
    # Error handling is enabled only in browser-facing locations below.
    location = /_coyote4_unavailable.html {
        internal;
        alias "${error_page_path}";
        default_type text/html;
        charset utf-8;
        etag off;
        if_modified_since off;
    }
EOF

# Emit dedicated large-payload locations, preserving the prefix gate and trusted headers.
for endpoint in sample-bundle sample-bundle/upload sample-bundle/async sample-bundle/upload/async collection collection/async collection/upload collection/bulk collection/bulk/async; do
  for base in "" ${prefix:+"$prefix"}; do
    api_path="/api/v1/internal/ingest/$endpoint"
    cat >>"$output_path" <<EOF
    location = ${base}${api_path} {
        client_max_body_size ${ingest_limit};
EOF
    if [ -n "$prefix" ] && [ -z "$base" ]; then
      printf '        if ($http_x_forwarded_prefix != "%s") { return 404; }\n' "$prefix" >>"$output_path"
    fi
    cat >>"$output_path" <<EOF
        proxy_set_header X-Forwarded-Prefix "$prefix";
$(proxy_identity_headers)
        proxy_pass \$api_target${api_path}\$is_args\$args;
    }
EOF
  done
done

if [ -n "$script_name" ] && [ "$script_name" != "/" ]; then
  cat >>"$output_path" <<EOF

    location /api/ {
        if (\$http_x_forwarded_prefix != "${script_name}") {
            return 404;
        }
        proxy_set_header X-Forwarded-Prefix ${script_name};
$(proxy_identity_headers)
        proxy_pass \$api_target;
    }

    location /docs-site/ {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        if (\$http_x_forwarded_prefix != "${script_name}") {
            return 404;
        }
        proxy_set_header X-Forwarded-Prefix ${script_name};
        rewrite ^/docs-site/?(.*)\$ /\$1 break;
$(proxy_identity_headers)
        proxy_pass \$docs_target;
    }

    location = ${script_name}/api/v1/internal/metrics { return 404; }

    location = ${script_name} {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        proxy_set_header X-Forwarded-Prefix ${script_name};
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
$(proxy_identity_headers)
        proxy_pass \$frontend_target${script_name}/;
    }

    location ${script_name}/api/ {
        proxy_set_header X-Forwarded-Prefix ${script_name};
        rewrite ^${script_name}(/api/.*)\$ \$1 break;
$(proxy_identity_headers)
        proxy_pass \$api_target;
    }

    location ${script_name}/docs-site/ {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        proxy_set_header X-Forwarded-Prefix ${script_name};
        rewrite ^${script_name}/docs-site/?(.*)\$ /\$1 break;
$(proxy_identity_headers)
        proxy_pass \$docs_target;
    }

    location ${script_name}/ {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        proxy_set_header X-Forwarded-Prefix ${script_name};
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
$(proxy_identity_headers)
        proxy_pass \$frontend_target;
    }

    location / {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        if (\$http_x_forwarded_prefix != "${script_name}") {
            return 404;
        }
        proxy_set_header X-Forwarded-Prefix ${script_name};
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        rewrite ^/\$ ${script_name}/ break;
        rewrite ^(.+)\$ ${script_name}\$1 break;
$(proxy_identity_headers)
        proxy_pass \$frontend_target;
    }
EOF
else
  cat >>"$output_path" <<EOF

    location /api/ {
$(proxy_identity_headers)
        proxy_pass \$api_target;
    }

    location /docs-site/ {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        rewrite ^/docs-site/?(.*)\$ /\$1 break;
$(proxy_identity_headers)
        proxy_pass \$docs_target;
    }

    location / {
        error_page 500 502 503 504 /_coyote4_unavailable.html;
        proxy_intercept_errors on;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
$(proxy_identity_headers)
        proxy_pass \$frontend_target;
    }
EOF
fi

cat >>"$output_path" <<EOF
}
EOF
