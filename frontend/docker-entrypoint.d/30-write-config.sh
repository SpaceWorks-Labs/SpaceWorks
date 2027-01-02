#!/bin/sh
set -eu

json_escape() {
  printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}

fail() {
  echo "Invalid runtime config: $1" >&2
  exit 1
}

validate_js_string() {
  name="$1"
  value="$2"
  case "$value" in *'
'*) fail "$name contains unsafe characters" ;; esac
  if printf '%s' "$value" | grep -q '[[:cntrl:]"\\`<>]'; then
    fail "$name contains unsafe characters"
  fi
}

validate_api_url() {
  value="$1"
  validate_js_string "TENANT_API_URL" "$value"
  case "$value" in
    /*|http://*|https://*) ;;
    *) fail "TENANT_API_URL must be a relative /api path or an http(s) URL" ;;
  esac
}

validate_tenant_token() {
  value="$1"
  validate_js_string "TENANT_TOKEN" "$value"
  token_len="$(printf '%s' "$value" | wc -c | tr -d ' ')"
  if [ "$token_len" -gt 256 ]; then
    fail "TENANT_TOKEN must be 256 characters or fewer"
  fi
  case "$value" in
    *[!A-Za-z0-9._:-]*) fail "TENANT_TOKEN may only contain letters, numbers, dot, underscore, colon, and dash" ;;
  esac
}

api_url="${TENANT_API_URL:-${VITE_API_URL:-/api}}"
tenant_token="${TENANT_TOKEN:-${VITE_TENANT_TOKEN:-}}"
case "${TENANT_ORIGIN_BOOTSTRAP:-}" in
  true|1) origin_bootstrap=true ;;
  *) origin_bootstrap=false ;;
esac
# On unless explicitly turned off; Compose passes Python-style "True"/"False".
case "$(printf %s "${UI_DELIGHT_ENABLED:-true}" | tr "[:upper:]" "[:lower:]")" in false|0|no|off) delight_enabled=false ;; *) delight_enabled=true ;; esac
case "$(printf %s "${UI_EASTER_EGGS_ENABLED:-true}" | tr "[:upper:]" "[:lower:]")" in false|0|no|off) eggs_enabled=false ;; *) eggs_enabled=true ;; esac
config_path="${TENANT_CONFIG_PATH:-/usr/share/nginx/html/config.js}"

validate_api_url "$api_url"
validate_tenant_token "$tenant_token"

# The browser sends presigned uploads to, and follows signed downloads from, object storage only at
# this deployment's storage origin (lib/urlSafety.ts, lib/storageUpload.ts). Prebuilt images have no
# build-time VITE_EVENT_UPLOAD_ORIGINS, so the origin of the backend's AWS_S3_PUBLIC_ENDPOINT_URL is
# published here at runtime.
storage_origins=""
storage_endpoint="${AWS_S3_PUBLIC_ENDPOINT_URL:-}"
if [ -n "$storage_endpoint" ]; then
  validate_js_string "AWS_S3_PUBLIC_ENDPOINT_URL" "$storage_endpoint"
  storage_origin="$(printf '%s' "$storage_endpoint" | tr '[:upper:]' '[:lower:]' | sed -n 's|^\(https\{0,1\}://[^/?#@]\{1,\}\)\([/?#].*\)\{0,1\}$|\1|p')"
  [ -n "$storage_origin" ] || fail "AWS_S3_PUBLIC_ENDPOINT_URL must be an http(s) URL"
  storage_origins="\"$(json_escape "$storage_origin")\""
fi

cat > "$config_path" <<EOF
window.__TENANT__ = {
  apiUrl: "$(json_escape "$api_url")",
  tenantToken: "$(json_escape "$tenant_token")",
  originBootstrap: $origin_bootstrap,
  storageOrigins: [$storage_origins],
  uiDelightEnabled: $delight_enabled,
  uiEasterEggsEnabled: $eggs_enabled
};
EOF
