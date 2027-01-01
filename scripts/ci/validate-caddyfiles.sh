#!/usr/bin/env bash
# `caddy validate` on every shipped Caddyfile, with every snippet it can import, using the image the
# compose files run. A directive that version does not take stops the edge from starting at all.
# CADDY_BIN=<path to caddy> validates with a local program instead of Docker.
set -euo pipefail
repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
image="$(sed -n 's/^ *image: *\(caddy:[^ ]*\).*/\1/p' "$repo/docker/compose.tls.yml" | head -1)"

mkdir -p "$work/edge-trust" "$work/certs"
cp "$repo"/deploy/Caddyfile* "$repo"/deploy/*.caddy "$work/"
# Caddy refuses a certificate without a name. Git Bash would turn /CN=... into a path, hence the exclusion.
MSYS2_ARG_CONV_EXCL='/CN=' openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=example.com" \
  -addext "subjectAltName=DNS:example.com,DNS:*.example.com" \
  -keyout "$work/certs/spaceworks.key" -out "$work/certs/spaceworks.crt" >/dev/null 2>&1
chmod -R a+rX "$work"

root=/etc/caddy
if [ -n "${CADDY_BIN:-}" ]; then
  root="$(cygpath -m "$work" 2>/dev/null || echo "$work")"
  sed -i "s#/etc/caddy#$root#g" "$work"/Caddyfile* "$work"/*.caddy
fi

validate() {  # <Caddyfile> <storage snippet> <tunnel off|on> <control plane false|true>
  echo "== $1 storage=$2 tunnel=$3 control-plane=$4"
  local env=(PUBLIC_DOMAIN=app.example.com TLS_EMAIL=admin@example.com STORAGE_DOMAIN=files.example.com
    PLATFORM_DOMAIN=example.com PLATFORM_FIRST_HOST=example.com PLATFORM_ORIGIN_HOST=origin.example.com
    "STORAGE_CADDY_CONFIG=$root/$2" "CONTROL_PLANE_TUNNEL=$3" "CONTROL_PLANE_PROXY=$4"
    "CONTROL_PLANE_ALLOW_CIDRS=0.0.0.0/0 ::/0")
  if [ -n "${CADDY_BIN:-}" ]; then
    env "${env[@]}" "$CADDY_BIN" validate --adapter caddyfile --config "$root/$1"
  else
    local flags=() pair
    for pair in "${env[@]}"; do flags+=(-e "$pair"); done
    docker run --rm "${flags[@]}" -v "$work:/etc/caddy:ro" "$image" \
      caddy validate --adapter caddyfile --config "/etc/caddy/$1"
  fi
}

for edge in Caddyfile Caddyfile.saas Caddyfile.saas-install; do
  validate "$edge" storage-disabled.caddy off false
  validate "$edge" storage.caddy on true
done
# The Cloudflare overlay mounts this snippet into the folder Caddyfile imports.
cp "$work/edge-trust-on.caddy" "$work/edge-trust/on.caddy"
validate Caddyfile storage.caddy off false
echo "All Caddy configurations are valid."
