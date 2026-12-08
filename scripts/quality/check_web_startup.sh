#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Exercise the three packaged web services together on an isolated local bridge.
set -euo pipefail
: "${1:?Usage: check_web_startup.sh FRONTEND_IMAGE DOCS_IMAGE PROXY_IMAGE}" "${2:?}" "${3:?}"
socket=${DOCKER_HOST:-$(docker context inspect --format '{{(index .Endpoints "docker").Host}}')}
[[ $socket == unix://* ]] || { echo "A local Unix Docker socket is required" >&2; exit 1; }
engine=(docker --host "$socket")
network=$("${engine[@]}" network create --internal "coyote4-web-check-$$-$RANDOM")
containers=()
cleanup() {
    if (( ${#containers[@]} )); then "${engine[@]}" rm -f "${containers[@]}" >/dev/null; fi
    "${engine[@]}" network rm "$network" >/dev/null
}
trap cleanup EXIT

run_web() {
    local alias=$1 limit=$2
    shift 2
    local id
    id=$("${engine[@]}" run -d --pull=never --network "$network" --network-alias "$alias" \
        --read-only --cap-drop=ALL --security-opt=no-new-privileges --pids-limit=256 \
        --tmpfs "/tmp:size=$limit,mode=1777" --add-host monitor:127.0.0.1 \
        --health-interval=1s --health-timeout=3s --health-start-period=0s "$@")
    containers+=("$id")
}
prefix=/web-check
run_web frontend 32m -e SCRIPT_NAME="$prefix" "$1"
run_web docs 32m "$2"
run_web proxy 512m -e SCRIPT_NAME="$prefix" -e ENV_NAME=stage \
    -e COYOTE4_NGINX_FRONTEND_UPSTREAM=http://frontend:3000 \
    -e COYOTE4_NGINX_DOCS_UPSTREAM=http://docs:8080 \
    -e COYOTE4_NGINX_API_UPSTREAM=http://api:8001 "$3"

for ((attempt=0; attempt<30; attempt++)); do
    states=$("${engine[@]}" inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "${containers[@]}")
    [[ $states != *exited* ]] || break
    [[ $states == $'running healthy\nrunning healthy\nrunning healthy' ]] && break
    sleep 1
done
if [[ $states != $'running healthy\nrunning healthy\nrunning healthy' ]]; then
    printf 'Frontend, docs and proxy startup states:\n%s\n' "$states" >&2
    for id in "${containers[@]}"; do "${engine[@]}" logs --tail 8 "$id" >&2; done
    exit 1
fi
for id in "${containers[@]}"; do
    uid=$("${engine[@]}" exec "$id" id -u)
    [[ $uid =~ ^[1-9][0-9]*$ ]] || { echo "Expected a non-root web service" >&2; exit 1; }
done

check_page() {
    local upstream=$1 route=$2 expected actual
    expected=$("${engine[@]}" exec "$upstream" cat /usr/share/nginx/html/index.html | sha256sum)
    actual=$("${engine[@]}" exec "${containers[2]}" wget -q -O- "http://127.0.0.1:8088$prefix$route" | sha256sum)
    [[ $actual == "$expected" ]] || { echo "Unexpected document at $prefix$route" >&2; return 1; }
}
check_page "${containers[0]}" /
check_page "${containers[1]}" /docs-site/index.html
echo "All three web services are healthy and both proxied pages match their packaged contents."
