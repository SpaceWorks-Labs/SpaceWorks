#!/usr/bin/env bash
# The web address of a server: does DNS point here, and which settings hold it (persona-fx-backup F7, F9).
# Sourced by the setup questions, change-web-address.sh and apply-settings.sh. Prints advice; changes nothing.

domain_addresses() {
  if command -v getent >/dev/null 2>&1; then
    timeout 5 getent ahosts "$1" 2>/dev/null | awk '{print $1}' | sort -u
  elif command -v python3 >/dev/null 2>&1; then
    python3 -I -c 'import socket, sys
print("\n".join(sorted({row[4][0] for row in socket.getaddrinfo(sys.argv[1], 443)})))' "$1" 2>/dev/null
  fi
}

# How the internet sees this server. Empty when it cannot be found out; never an error.
server_public_address() { curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || true; }

# True when every name has an address. Names that point elsewhere only get a warning: behind Cloudflare
# or a provider's address translation that is normal.
check_domain_dns() {
  local own name found wrong=0 missing=0
  command -v getent >/dev/null 2>&1 || command -v python3 >/dev/null 2>&1 || return 0
  own="$(server_public_address)"
  [[ "$own" =~ ^[0-9a-fA-F.:]+$ ]] || own=''
  for name in "$@"; do
    found="$(domain_addresses "$name" || true)"
    if [[ -z "$found" ]]; then
      echo "  DNS: $name has no address yet."; missing=1
    elif [[ -n "$own" && $'\n'"$found"$'\n' != *$'\n'"$own"$'\n'* ]]; then
      echo "  DNS: $name points to $(printf '%s' "$found" | tr '\n' ' '), but this server is $own."; wrong=1
    fi
  done
  if [[ "$missing" == 1 || "$wrong" == 1 ]]; then
    echo '  Where you bought the domain, add these records, then wait until they work (up to an hour):'
    for name in "$@"; do echo "    $name   A   ${own:-<the public IPv4 address of this server>}"; done
    echo '  Also let TCP ports 80 and 443 in: in ufw or firewalld, and in the firewall of your cloud provider.'
    [[ "$wrong" == 0 ]] || echo '  If Cloudflare or another proxy stands in front of this server, a different address is normal.'
  fi
  [[ "$missing" == 0 ]]
}

# Ask the public address the way a browser does: real DNS and a real certificate. The probes of apply-settings.sh
# ask this machine only, so they pass while nobody outside can open the site. Any answer counts,
# except 520 to 530: that is Cloudflare in front, saying it cannot reach this server. Waits a minute.
check_public_https() {
  local attempt name code open=("$@") failed=()
  for attempt in {1..7}; do
    failed=()
    for name in "${open[@]}"; do
      code="$(curl --silent --max-time 5 -o /dev/null -w '%{http_code}' "https://$name/")" || code=520
      if [[ "$code" =~ ^5[23][0-9]$ && "$code" -le 530 ]]; then failed+=("$name"); fi
    done
    [[ ${#failed[@]} -gt 0 ]] || return 0
    open=("${failed[@]}")
    [[ "$attempt" == 7 ]] || sleep 5
  done
  for name in "${failed[@]}"; do echo "  WARNING: https://$name does not open yet, or has no valid certificate."; done
  echo '  The new settings stay. Check that DNS points here and that TCP ports 80 and 443 are open, in the firewall of this'
  echo '  server and of your provider. Then wait some minutes: Caddy tries again for the certificate by itself.'
  echo '  Some networks do not let a server open its own public address. Try the address on a phone too.'
}

# Someone who works over SSH cannot open a site that listens on localhost only. sudo drops SSH_CONNECTION,
# so ask who is signed in as well; "(:0)" is the desktop of this computer.
remote_session() {
  [[ -n "${SSH_CONNECTION:-}" ]] || who -m 2>/dev/null | grep -q '([^:)][^)]*)'
}

valid_public_domain() {
  [[ ${#1} -le 247 && "$1" =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]([a-z0-9-]{0,61}[a-z0-9])?$ ]]
}

# Replace one entry of a comma-separated list; add the new one when the old one is not there.
replace_in_list() {
  local item result='' placed=0 items=()
  IFS=, read -ra items <<< "$1"
  for item in ${items[@]+"${items[@]}"}; do
    item="${item//[[:space:]]/}"  # people write "one, two"
    [[ -n "$item" && "$item" != "$3" ]] || continue
    if [[ "$item" == "$2" ]]; then item="$3"; placed=1; fi
    result+="${result:+,}$item"
  done
  [[ "$placed" == 1 ]] || result="$3${result:+,$result}"
  printf '%s' "$result"
}

# Fill `changes` (KEY=value, or -KEY to remove) and `NEW_LAYER` for a new web address.
# The settings are the ones setup-write-environment.sh writes for the same answers.
web_address_changes() {
  local domain="$1" email="$2" https old_host old_origin origin="https://$1" name
  https="$(deployment_value ENABLE_HTTPS)"
  old_origin="$(deployment_value PUBLIC_APP_BASE_URL)"; old_origin="${old_origin%/}"
  old_host="$(deployment_value PUBLIC_DOMAIN)"; old_host="${old_host:-${old_origin#*://}}"
  # The health checks inside the server ask for localhost, so that name always stays allowed.
  [[ "$old_host" != localhost && "$old_host" != 127.0.0.1 ]] || old_host=''
  NEW_LAYER="$LAYER"
  if [[ "$https" != true ]]; then
    NEW_LAYER=tls
    changes+=(ENABLE_HTTPS=true AUTH_COOKIE_SECURE=true AUTH_COOKIE_SAMESITE=None TRUST_X_FORWARDED_PROTO=true
      TRUSTED_PROXY_COUNT=1 -HTTP_PORT_BIND -API_BIND)
  fi
  [[ -z "$email" ]] || changes+=("TLS_EMAIL=$email")
  changes+=("PUBLIC_DOMAIN=$domain" "PUBLIC_APP_BASE_URL=$origin"
    "ALLOWED_HOSTS=$(replace_in_list "$(deployment_value ALLOWED_HOSTS)" "$old_host" "$domain")")
  for name in CORS_ALLOWED_ORIGINS CSRF_TRUSTED_ORIGINS PLATFORM_STAFF_ORIGINS; do
    changes+=("$name=$(replace_in_list "$(deployment_value "$name")" "$old_origin" "$origin")")
  done
  if [[ "$(deployment_value SPACEWORKS_STORAGE)" != external ]]; then
    changes+=("STORAGE_DOMAIN=files.$domain" STORAGE_CADDY_CONFIG=/etc/caddy/storage.caddy
      "AWS_S3_PUBLIC_ENDPOINT_URL=https://files.$domain" "PUBLIC_IMAGE_BASE_URL=https://files.$domain/public-images"
      "MINIO_CORS_ALLOWED_ORIGINS=$(replace_in_list "$(deployment_value MINIO_CORS_ALLOWED_ORIGINS)" "$old_origin" "$origin")"
      MINIO_API_BIND=127.0.0.1)
  fi
}
