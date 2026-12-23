#!/bin/sh
set -eu
# Runs after runtime tenant config; configuration is opt-in and never interpolated unchecked.
script="${WEB_ANALYTICS_SCRIPT_URL:-}"
collect="${WEB_ANALYTICS_COLLECT_URL:-}"
domain="${WEB_ANALYTICS_DOMAIN:-}"
headers="${WEB_ANALYTICS_HEADERS_PATH:-/etc/nginx/analytics-headers.conf}"
printf '%s\n' 'add_header Referrer-Policy strict-origin always;' > "$headers"
# nginx stops inheriting server headers as soon as a location adds any header.
# Keep framing protection in the include used by every SPA/static location, even
# when analytics is disabled. Backend embeds intentionally do not include it.
printf '%s\n' 'add_header X-Frame-Options "DENY" always;' \
  'add_header X-Content-Type-Options "nosniff" always;' \
  "add_header Content-Security-Policy \"frame-ancestors 'none'\" always;" >> "$headers"
fail() { echo 'Invalid WEB_ANALYTICS configuration' >&2; exit 1; }
matches() {
  case "$1" in *'
'*) return 1 ;; esac
  printf '%s' "$1" | grep -Eq "$2"
}
origin() {
  matches "$1" '^https://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._/-]*)?$' || fail
  printf '%s' "$1" | sed -E 's#^(https://[^/]+).*#\1#'
}
script_origin=''
collect_origin=''
if [ -n "$script$collect$domain" ]; then
  [ -n "$script" ] && [ -n "$collect" ] && [ -n "$domain" ] || fail
  script_origin="$(origin "$script")"
  collect_origin="$(origin "$collect")"
  printf '%s' "$script" | grep -Eq '[./-]manual[.-]' || fail
  matches "$domain" '^[A-Za-z0-9.-]{1,253}$' || fail
fi
telemetry_origins=''
for extra in $(printf '%s' "${WEB_TELEMETRY_ALLOWED_ORIGINS:-}" | tr ',' ' '); do
  validated="$(origin "$extra")"
  [ "$validated" = "$extra" ] || fail
  telemetry_origins="$telemetry_origins $validated"
done
mixpanel_origin=''
mixpanel_sdk_origin=''
mixpanel_token="${WEB_TELEMETRY_MIXPANEL_TOKEN:-}"
if [ -n "$mixpanel_token" ]; then
  case "$mixpanel_token" in *[!A-Za-z0-9_-]*) fail ;; esac
  [ "${#mixpanel_token}" -le 128 ] || fail
  mixpanel_origin="${WEB_TELEMETRY_MIXPANEL_API_HOST:-https://api.mixpanel.com}"
  mixpanel_sdk_origin="${WEB_TELEMETRY_MIXPANEL_SDK_HOST:-https://cdn.mxpnl.com}"
  for host in "$mixpanel_origin" "$mixpanel_sdk_origin"; do
    case "$host" in *[!A-Za-z0-9:/.-]*) fail ;; esac
    printf '%s' "$host" | grep -Eq '^https://[A-Za-z0-9]+([.-][A-Za-z0-9]+)*(:[0-9]{1,5})?$' || fail
  done
  # The request origin is unknown at container startup (custom tenant domains).
  # Refuse same-origin mirrors in the emitted config, before any SDK can load.
  cat >> "${TENANT_CONFIG_PATH:-/usr/share/nginx/html/config.js}" <<EOF
window.__MIXPANEL__ = new URL("$mixpanel_sdk_origin").origin === window.location.origin ? undefined : {token: "$mixpanel_token", apiHost: "$mixpanel_origin", sdkHost: "$mixpanel_sdk_origin"};
EOF
fi
# Cloudflare Turnstile (sign-in CAPTCHA) is allowed only when the deployment configured it;
# its widget frame needs no frame-src entry because this policy sets no frame-src at all.
turnstile_origin=''
[ -z "${TURNSTILE_SITE_KEY:-}" ] || turnstile_origin=' https://challenges.cloudflare.com'
# Every deployment gets a script baseline, so an injected <script> has a CSP backstop even with
# analytics and telemetry off. index.html carries no inline script (boot code is /boot.js), so
# neither 'unsafe-inline' nor a hash is needed. connect-src stays unset here: API and object-storage
# origins vary per deployment and are declared only by the opt-in policy below.
script_sources="'self' 'wasm-unsafe-eval' https://accounts.google.com https://appleid.cdn-apple.com"
# Firebase Auth sign-in (decision 949) loads Google's gapi script and calls Identity Toolkit; only
# when this deployment chose Firebase, never by default. Supabase sign-in is a redirect (no CSP need).
firebase_connect=''
if [ "${IDENTITY_PROVIDER:-}" = firebase ]; then
  script_sources="$script_sources https://apis.google.com"
  firebase_connect=' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com'
fi
baseline="object-src 'none'; base-uri 'self'"
if [ -z "$script$collect$domain$telemetry_origins$mixpanel_origin" ]; then
  printf '%s\n' "add_header Content-Security-Policy \"script-src $script_sources$turnstile_origin; $baseline\" always;" >> "$headers"
  exit 0
fi
extra_origins=''
for extra in ${WEB_ANALYTICS_EXTRA_CONNECT_ORIGINS:-}; do
  validated="$(origin "$extra")"
  [ "$validated" = "$extra" ] || fail
  extra_origins="$extra_origins $validated"
done
# Uploads PUT straight to object storage and the API may live elsewhere, so both origins are always admitted here.
# They were already checked by 30-write-config.sh; a value that is not a plain http(s) origin is refused again.
deployment_origins=''
for address in "${AWS_S3_PUBLIC_ENDPOINT_URL:-}" "${TENANT_API_URL:-}"; do
  case "$address" in ''|/*) continue ;; esac
  matches "$address" '^https?://[A-Za-z0-9.-]+(:[0-9]+)?(/[^[:space:]";]*)?$' || fail
  deployment_origins="$deployment_origins $(printf '%s' "$address" | sed -E 's#^(https?://[^/]+).*#\1#')"
done
# Opt-in deployments declare any further external origin here explicitly.
printf '%s\n' "add_header Content-Security-Policy \"script-src $script_sources $script_origin$telemetry_origins$turnstile_origin${mixpanel_sdk_origin:+ $mixpanel_sdk_origin}; connect-src 'self' https://accounts.google.com https://oauth2.googleapis.com https://appleid.apple.com$firebase_connect $collect_origin$deployment_origins$extra_origins$telemetry_origins$turnstile_origin${mixpanel_origin:+ $mixpanel_origin}; $baseline\" always;" >> "$headers"
if [ -n "$script" ]; then
cat >> "${TENANT_CONFIG_PATH:-/usr/share/nginx/html/config.js}" <<EOF
window.__WEB_ANALYTICS__ = {scriptUrl: "$script", collectUrl: "$collect", domain: "$domain"};
EOF
fi
