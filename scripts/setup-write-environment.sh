#!/usr/bin/env bash
# env_setting() (installer/env-file.sh) quotes every value so that Compose reads back exactly what the
# owner typed. The first settings file is built beside its final name and renamed when complete.
source "$(dirname "${BASH_SOURCE[0]}")/installer/env-file.sh"
source "$(dirname "${BASH_SOURCE[0]}")/installer/outside-services.sh"
source "$(dirname "${BASH_SOURCE[0]}")/installer/environment-continuity.sh"

write_setup_environment() { build_settings_file compose_setup_environment; }
compose_setup_environment() {
  [[ "${ANSWERS_CONFIRMED:-}" == yes ]] || die 'Confirm the deployment questions first.'
  check_recovered_keys
  if [[ "$HTTPS_MODE" == 1 ]]; then
    [[ "$WEBHOST" == localhost || "$WEBHOST" == 127.0.0.1 ]] \
      || die 'Plain HTTP is restricted to loopback; LAN addresses require HTTPS.'
    [[ "$HOSTING_MODEL" != 3 && "$RUN_FRONTEND" == 1 && -z "${SITE_ORIGINS:-}" ]] \
      || die 'This topology requires HTTPS.'
  fi
  if [[ "$HTTPS_MODE" == 4 ]]; then
    [[ "$HOSTING_MODEL" != 3 && "$STORAGE" == 2 && "${CLOUDFLARE_TUNNEL_TOKEN:-}" =~ ^[A-Za-z0-9+/=_-]{20,}$ ]] \
      || die 'The Cloudflare Tunnel option needs a single-domain install, outside file storage and the tunnel token.'
    # The tunnel never carries the control panel and publishes no port for an SSH tunnel either.
    CONTROL_PLANE_PROXY=false; CONTROL_PLANE_ALLOW_CIDRS=''; CONTROL_PLANE_TUNNEL_PORT=''
  fi
  local scheme=http app_url origins proxy_count=1 layer=none
  [[ "$HTTPS_MODE" == 1 ]] || scheme=https
  app_url="$scheme://$WEBHOST"
  [[ "$HOSTING_MODEL" != 3 ]] || app_url="https://$MS_SUBDOMAIN.$PLATFORM_DOMAIN"
  origins="${SITE_ORIGINS:-$app_url}"
  [[ -z "$SITE_ORIGINS" ]] || app_url="${SITE_ORIGINS%%,*}"
  [[ "$HTTPS_MODE" != 2 && "$HTTPS_MODE" != 4 ]] || layer=tls
  [[ "$HOSTING_MODEL" != 3 ]] || layer=saas
  printf '%s\n' "$layer" > "$ROOT/.spaceworks-layer"
  export SPACEWORKS_COMPOSE_LAYER="$layer"
  # The database-pointer reader accepts literal assignments; generated alphanumerics
  # need no dotenv quotes and must match the passwords Compose gives PostgreSQL.
  env_file_update "$SETTINGS_FILE" "POSTGRES_PASSWORD=$(rand_key 32)" "POSTGRES_APP_PASSWORD=$(rand_key 32)" || die 'The settings file could not be written.'
  env_setting MINIO_ROOT_USER "$(rand_key 24)"
  env_setting MINIO_ROOT_PASSWORD "$(rand_key 40)"
  env_setting SECRET_KEY "$(given_or_new SECRET_KEY rand_key 50)"
  env_setting EVENT_STATION_PIN_PEPPER "$(given_or_new EVENT_STATION_PIN_PEPPER rand_key 50)"
  env_setting API_CLIENT_ENC_KEY "$(given_or_new API_CLIENT_ENC_KEY fernet_key)"
  env_setting AUDIT_MAC_MASTER_KEY "$(given_or_new AUDIT_MAC_MASTER_KEY fernet_key)"
  # Finance encryption is mandatory even when optional PII encryption is off.
  env_setting PII_MASTER_KEY "$(given_or_new PII_MASTER_KEY fernet_key)"
  env_setting PII_SEARCH_HASH_KEY "$(given_or_new PII_SEARCH_HASH_KEY fernet_key)"
  write_given_older_keys
  write_continuity_keys "$SETTINGS_FILE"
  source "$(dirname "${BASH_SOURCE[0]}")/installer/setup-scan.sh"
  write_setup_scanner_environment || die 'Invalid scanner selection.'
  configure_release_repository || die 'Invalid GitHub repository.'
  env_setting SPACEWORKS_REPOSITORY "$SPACEWORKS_REPOSITORY"
  env_setting MAKERSPACE_BACKEND_IMAGE "$MAKERSPACE_BACKEND_IMAGE"
  env_setting MAKERSPACE_FRONTEND_IMAGE "$MAKERSPACE_FRONTEND_IMAGE"
  env_setting SPACEWORKS_OPS_HOST_DIR "${SPACEWORKS_OPS_HOST_DIR:-/var/lib/spaceworks/ops}"
  env_setting SPACEWORKS_HOST_STATE_DIR "${SPACEWORKS_HOST_STATE_DIR:-/var/lib/spaceworks/host}"
  env_setting SPACEWORKS_HOSTING_MODEL "$HOSTING_MODEL"
  env_setting SPACEWORKS_RUN_FRONTEND "$([[ "$RUN_FRONTEND" == 1 ]] && echo yes || echo no)"
  env_setting SPACEWORKS_STORAGE "$([[ "$STORAGE" == 1 ]] && echo bundled || echo external)"
  env_setting SPACEWORKS_EDITION "$SPACEWORKS_EDITION"
  # Scheduler mode is unquoted: the topology authority reads this key literally.
  env_file_update "$SETTINGS_FILE" SPACEWORKS_SCHEDULER_MODE=image || die 'The settings file could not be written.'
  env_setting ALLOWED_HOSTS "$WEBHOST,localhost,127.0.0.1,backend"
  env_setting CORS_ALLOWED_ORIGINS "$origins"
  env_setting CSRF_TRUSTED_ORIGINS "$origins"
  env_setting PUBLIC_APP_BASE_URL "$app_url"
  env_setting HTTP_PORT "$([[ "$HTTPS_MODE" == 3 ]] && echo 8080 || echo 80)"
  env_setting ENABLE_HTTPS "$([[ "$HTTPS_MODE" == 1 ]] && echo false || echo true)"
  # Insecure cookies are permitted only after the loopback-only check above.
  env_setting AUTH_COOKIE_SECURE "$([[ "$HTTPS_MODE" == 1 ]] && echo false || echo true)"
  env_setting AUTH_COOKIE_SAMESITE "$([[ "$HTTPS_MODE" == 1 ]] && echo Lax || echo None)"
  env_setting HUB_LANDING_ENABLED "$([[ "${SETUP_HUB_LANDING:-Y}" =~ ^[Yy] ]] && echo true || echo false)"
  env_setting CONTROL_PLANE_PROXY "${CONTROL_PLANE_PROXY:-false}"
  [[ -z "${CONTROL_PLANE_ALLOW_CIDRS:-}" ]] || env_setting CONTROL_PLANE_ALLOW_CIDRS "$CONTROL_PLANE_ALLOW_CIDRS"
  [[ -z "${CONTROL_PLANE_TUNNEL_PORT:-}" ]] || env_setting CONTROL_PLANE_TUNNEL_PORT "$CONTROL_PLANE_TUNNEL_PORT"
  env_setting TRUST_X_FORWARDED_PROTO "$([[ "$HTTPS_MODE" == 1 ]] && echo false || echo true)"
  if [[ "$HTTPS_MODE" == 1 ]]; then
    env_setting HTTP_PORT_BIND 127.0.0.1
    env_setting API_BIND 127.0.0.1
    env_setting MINIO_API_BIND 127.0.0.1
    env_setting MINIO_CONSOLE_BIND 127.0.0.1
  fi
  if [[ "$HTTPS_MODE" == 3 ]]; then
    env_setting HTTP_PORT_BIND 127.0.0.1
    env_setting API_BIND 127.0.0.1
    env_setting API_PORT 8080
    proxy_count=2
  fi
  [[ "$HTTPS_MODE" != 4 ]] || proxy_count=2  # client, then the cloudflared connector (see below)
  env_setting TRUSTED_PROXY_COUNT "$proxy_count"
  env_setting PUBLIC_DOMAIN "$PUBLIC_DOMAIN"
  [[ "$HTTPS_MODE" != 4 || -n "$TLS_EMAIL" ]] || TLS_EMAIL="${ADMINEMAIL:-}"  # Caddy's global block wants one
  env_setting TLS_EMAIL "$TLS_EMAIL"
  if [[ "$HTTPS_MODE" == 4 ]]; then
    # cloudflared dials out; Cloudflare, then the connector, then Caddy sit in front of the backend, and
    # Caddy (docker/compose.cloudflared.yml) trusts the connector, so X-Forwarded-For ends client, connector.
    env_setting SPACEWORKS_TUNNEL cloudflare
    env_setting CLOUDFLARE_TUNNEL_TOKEN "$CLOUDFLARE_TUNNEL_TOKEN"
  fi
  if [[ "$HOSTING_MODEL" == 3 ]]; then
    env_setting CADDY_SAAS_CONFIG ./deploy/Caddyfile.saas-install
    env_setting PLATFORM_DOMAIN "$PLATFORM_DOMAIN"
    env_setting PLATFORM_FIRST_HOST "$MS_SUBDOMAIN.$PLATFORM_DOMAIN"
    env_setting PLATFORM_DOMAIN_SUFFIX ".$PLATFORM_DOMAIN"
    env_setting PLATFORM_SUBDOMAIN_AUTO_TLS true
    env_setting PLATFORM_ORIGIN_HOST "origin.$PLATFORM_DOMAIN"
    env_setting BEHIND_TRUSTED_PROXY true
    env_setting PLATFORM_STAFF_ORIGINS "https://$PLATFORM_DOMAIN${SITE_ORIGINS:+,${SITE_ORIGINS%%,*}}"
    env_setting INFRA_HOSTS "localhost,127.0.0.1,backend,origin.$PLATFORM_DOMAIN,files.$PLATFORM_DOMAIN,$MS_SUBDOMAIN.$PLATFORM_DOMAIN,$PLATFORM_DOMAIN"
  fi
  # The superadmin signs in only from a platform origin (release 2). On a self-host the
  # platform console is the site itself; a hosted platform sets its own above.
  [[ "$HOSTING_MODEL" == 3 ]] || env_setting PLATFORM_STAFF_ORIGINS "$app_url"
  env_setting SPACEWORKS_WEB_UPSTREAM "$([[ "$RUN_FRONTEND" == 1 ]] && echo frontend:80 || echo api-edge:80)"
  if [[ "$STORAGE" == 2 ]]; then
    env_setting AWS_S3_ENDPOINT_URL "$S3_ENDPOINT"
    env_setting AWS_S3_PUBLIC_ENDPOINT_URL "${S3_PUBLIC_ENDPOINT:-$S3_ENDPOINT}"
    env_setting AWS_S3_REGION_NAME "$S3_REGION"
    env_setting AWS_ACCESS_KEY_ID "$S3_ACCESS_KEY"
    env_setting AWS_SECRET_ACCESS_KEY "$S3_SECRET_KEY"
    env_setting AWS_STORAGE_BUCKET_NAME "$PRIVATE_BUCKET"
    env_setting PUBLIC_IMAGE_BUCKET "$IMAGE_BUCKET"
    env_setting PUBLIC_IMAGE_BASE_URL "$IMAGE_BASE_URL"
    env_setting STORAGE_PRESIGN_METHOD "$PRESIGN_METHOD"
  elif [[ "$HTTPS_MODE" != 1 ]]; then
    local storage_host="files.${PLATFORM_DOMAIN:-$WEBHOST}"
    env_setting STORAGE_DOMAIN "$storage_host"
    env_setting STORAGE_CADDY_CONFIG /etc/caddy/storage.caddy
    env_setting AWS_S3_PUBLIC_ENDPOINT_URL "https://$storage_host"
    env_setting PUBLIC_IMAGE_BASE_URL "https://$storage_host/public-images"
    env_setting MINIO_CORS_ALLOWED_ORIGINS "$origins"
    env_setting MINIO_API_BIND 127.0.0.1
  else
    env_setting AWS_S3_PUBLIC_ENDPOINT_URL "http://$WEBHOST:9000"
    env_setting PUBLIC_IMAGE_BASE_URL "http://$WEBHOST:9000/public-images"
    env_setting MINIO_CORS_ALLOWED_ORIGINS "$origins"
  fi
  write_outside_environment || die 'The outside services could not be written to the settings file.'
  forward_installer_environment || die 'The deployment settings could not be written to the settings file.'
}

# Encryption/fingerprint keys a fresh install generates. An operator-supplied value
# (for example recovered from escrow) is written instead of a generated one.
continuity_key_value() {
  case "$1" in
    PUSH_TOKEN_HMAC_KEY|MESSAGING_RECIPIENT_HASH_KEY) rand_key 64 ;;
    ACCOUNT_PII_MASTER_KEY) fernet_key ;;
    EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY) head -c 32 /dev/urandom | base64 ;;
    EVENT_REGISTRATION_CREDENTIAL_KEYS) printf '{"1":"%s"}' "$(head -c 32 /dev/urandom | base64)" ;;
  esac
}

# line-messages-01-r5 F1: mirrors apps/integrations/messaging/hash_key.py, the rule the backup
# archive writer and system check integrations.E002 apply (the drift test runs both on the same
# values). A key STOPs are stored under can never be changed, so a malformed one is refused here,
# before it is written. Empty passes, as in Python; generated values (rand_key 64) always pass.
recipient_hash_key_problem() {
  [[ -n "$1" ]] || return 0
  if [[ -n "$(printf '%s' "$1" | LC_ALL=C tr -d '\000-\177')" ]]; then echo 'is not ASCII'
  elif (( ${#1} < 32 )); then echo 'is shorter than 32 characters'
  elif [[ "$1" == *\\* ]]; then echo 'contains a backslash'
  fi
}

refuse_malformed_recipient_hash_key() {
  local problem
  # The other keys of this list: a backup of this server could not be restored (merge-continuity.py).
  [[ "$1" == MESSAGING_RECIPIENT_HASH_KEY || "$2" != *\\* ]] || die "$1 contains a backslash; a restore could not put it back."
  [[ "$1" == MESSAGING_RECIPIENT_HASH_KEY ]] || return 0
  problem="$(recipient_hash_key_problem "$2")"
  [[ -z "$problem" ]] \
    || die "$1 $problem; use at least 32 ASCII characters without a backslash (it can never be changed once STOPs are stored)."
}

CONTINUITY_KEY_NAMES=(PUSH_TOKEN_HMAC_KEY ACCOUNT_PII_MASTER_KEY MESSAGING_RECIPIENT_HASH_KEY
  EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY EVENT_REGISTRATION_CREDENTIAL_KEYS)

# Every key that was given, before the first is written: a refused run leaves the settings as they were.
check_supplied_continuity_keys() {
  local file="$1" name stored ENV_QUOTED
  for name in "${CONTINUITY_KEY_NAMES[@]}"; do
    [[ -n "${!name:-}" ]] || continue
    refuse_malformed_recipient_hash_key "$name" "${!name}" || return
    env_file_has "$name" "$file" || { check_key_form "$name" "${!name}"; continue; }
    stored="$(env_file_value "$name" "$file")" || return
    same_key "$name" "$stored" "${!name}" || refuse_other_stored_key "$name" "$file"
  done
  check_key_ring_version "$file" && check_account_key_is_its_own "$file"
}

write_continuity_keys() {
  local target="$1" name value
  check_supplied_continuity_keys "$target"
  for name in "${CONTINUITY_KEY_NAMES[@]}"; do
    value="${!name:-$(continuity_key_value "$name")}"
    env_setting "$name" "$value" "$target"
    [[ "$name" != EVENT_REGISTRATION_CREDENTIAL_KEYS ]] \
      || env_setting EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION "${EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION:-1}" "$target"
  done
}

# Upgrades never regenerate or replace a key. A key that was never declared cannot
# have protected anything (each consumer refuses without it), so it is added once.
backfill_absent_continuity_keys() {
  local name broker value added=()
  check_supplied_continuity_keys "$ROOT/.env" || return
  broker="$(deployment_value ACCOUNT_PII_KEY_BROKER)"
  for name in "${CONTINUITY_KEY_NAMES[@]}"; do
    env_file_has "$name" "$ROOT/.env" && continue
    [[ -n "${!name:-}" || "$name" != ACCOUNT_PII_MASTER_KEY || "${broker:-local}" == local ]] || continue
    # MESSAGING_RECIPIENT_HASH_KEY is its own random secret, never a copy of SECRET_KEY: suppressions
    # stored under SECRET_KEY (or SECRET_KEY_FALLBACKS) still match through protections._keys().
    value="${!name:-$(continuity_key_value "$name")}" || return
    added+=("$name=$value")
    [[ "$name" != EVENT_REGISTRATION_CREDENTIAL_KEYS ]] || env_file_has EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION "$ROOT/.env" \
      || added+=("EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION=${EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION:-1}")
  done
  env_settings_append "$ROOT/.env" ${added[@]+"${added[@]}"} || return
  chmod 600 "$ROOT/.env"
}

# Release 2 lets the superadmin sign in only from PLATFORM_STAFF_ORIGINS. A self-host set up
# before it has none, which would lock the superadmin out of the web console after the
# update: add the site's own origin once. A hosted platform (model 3) already has its own.
backfill_platform_staff_origin() {
  local origin
  env_file_has PLATFORM_STAFF_ORIGINS "$ROOT/.env" && return 0
  [[ "$(deployment_value SPACEWORKS_HOSTING_MODEL)" != 3 ]] || return 0
  origin="$(deployment_value PUBLIC_APP_BASE_URL)"
  [[ "$origin" =~ ^https?://[^/[:space:],]+$ ]] || return 0
  env_setting PLATFORM_STAFF_ORIGINS "$origin" "$ROOT/.env"
  chmod 600 "$ROOT/.env"
}

# Opt-in free profile: a private .env from the reviewed template with every secret
# generated here, the same way the full profile generates its own. No service starts.
write_free_profile_environment() { build_settings_file compose_free_profile_environment; }
compose_free_profile_environment() {
  local template="$ROOT/deploy/cloud/free.env.example" line name value
  [[ -f "$template" ]] || die 'The free-profile environment template is missing from this release.'
  check_recovered_keys
  while IFS= read -r line || [[ -n "$line" ]]; do
    [[ "$line" =~ ^([A-Z][A-Z0-9_]*)=\"(.*)\"$ ]] || continue
    name="${BASH_REMATCH[1]}"; value="${BASH_REMATCH[2]}"
    case "$name" in
      SECRET_KEY|EVENT_STATION_PIN_PEPPER) value="$(given_or_new "$name" rand_key 50)" ;;
      CRON_SECRET) value="${CRON_SECRET:-$value}" ;;
      FREE_TICK_SECRET) value="$(rand_key 48)" ;;
      API_CLIENT_ENC_KEY|AUDIT_MAC_MASTER_KEY|PII_MASTER_KEY|PII_SEARCH_HASH_KEY) value="$(given_or_new "$name" fernet_key)" ;;
      SPACEWORKS_DEPLOYMENT_ID) value="$(python3 -c 'import uuid; print(uuid.uuid4())')" ;;
    esac
    env_setting "$name" "$value"
  done < "$template"
  write_given_older_keys
  write_continuity_keys "$SETTINGS_FILE"
  env_setting SPACEWORKS_REPOSITORY "${SPACEWORKS_REPOSITORY:-SpaceWorks-Labs/SpaceWorks}"
}

# The last page of setup (decision 2248). $1 is the operations folder; the free profile has none.
print_key_backup_notice() {
  local ops="${1:-}" settings="$ROOT/.env"
  if [[ -z "$ops" ]]; then
    echo '  Back up the private .env now and keep the copy off this server. It holds SECRET_KEY and the'
    echo '  other keys that cannot be made again: without them the data they protect is unreadable.'
    return
  fi
  cat <<NOTICE

  IMPORTANT: copy these 3 files off this server today. If the server is lost and you have no copy,
  nobody can open your backups.

    $ops/work/age-identity.txt
        the platform key: opens the backups of the whole server
    $ops/restore-key/identity.txt
        the restore key: opens the backups of one space, and a space that is moved here
    $settings
        your settings and the keys that cannot be made again (SECRET_KEY, API_CLIENT_ENC_KEY,
        PII_MASTER_KEY and the others): without them private fields stay unreadable

  Check every copy. The long codes on both sides must be the same:
    on this server:    sudo sha256sum "$ops/work/age-identity.txt" "$ops/restore-key/identity.txt" "$settings"
    on your computer:  sha256sum <the copied file>   (Mac: shasum -a 256, Windows PowerShell: Get-FileHash)

  Keep the copies in two safe places, such as a password manager, and never send them by email or chat.
  Step by step: docs/hosting/backups.md, "Copy the keys off the server".
  Then open Platform overview in the staff console and choose "Confirm the copy". It reminds you until you do.
NOTICE
}

prepare_setup_proxy() {
  [[ "$FIRST_RUN" == 1 && "${HTTPS_MODE:-}" == 3 ]] || return 0
  write_proxy_nginx_config || return
  print_proxy_nginx_steps
  echo 'Enable the proxy before the public HTTPS checks can pass.'
  if [[ -f "$ROOT/.spaceworks-install.json" ]]; then
    printf 'If a check fails, enable the proxy and rerun the installer with --resume and SPACEWORKS_VERSION=%s in its environment.\n' "$MAKERSPACE_IMAGE_TAG"
  else
    echo 'If a check fails, rerun the same setup command after enabling the proxy.'
  fi
}
