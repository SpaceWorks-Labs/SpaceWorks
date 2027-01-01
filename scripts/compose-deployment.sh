#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/installer/env-file.sh"

# Every key that saved data depends on: the names of deploy/contracts/continuity.json. Compose lets a value in the
# shell win over the settings file. So one that the file does not hold would encrypt data now and be gone at the next start.
SAVED_KEY_NAMES=(SECRET_KEY API_CLIENT_ENC_KEY PII_MASTER_KEY PII_MASTER_KEY_PREVIOUS PII_SEARCH_HASH_KEY HMAC_SECRET
  PUSH_TOKEN_HMAC_KEY CRON_SECRET AUDIT_MAC_MASTER_KEY EVENT_STATION_PIN_PEPPER ACCOUNT_PII_MASTER_KEY
  ACCOUNT_PII_MASTER_KEY_PREVIOUS EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY EVENT_REGISTRATION_CREDENTIAL_KEYS
  TRUSTED_EDGE_INGRESS_SECRET MESSAGING_RECIPIENT_HASH_KEY SECRET_KEY_FALLBACKS MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS
  EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION)
# These decide which key opens or signs a backup or wraps a space key: only the settings file counts (check_file_only_names).
FILE_ONLY_NAMES=(BACKUP_AGE_RECIPIENT TENANT_MIGRATION_AGE_RECIPIENT BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY
  BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY PII_KEY_BROKER PII_AWS_KMS_KEY_ID PII_AWS_KMS_REGION PII_AWS_KMS_ENDPOINT_URL
  ACCOUNT_PII_KEY_BROKER ACCOUNT_PII_AWS_KMS_KEY_ID)

refuse_other_stored_key() {
  die "$1: $2 already holds another value than the one you gave. Nothing was changed, because data may be saved \
under the stored key. To keep the stored key, run the command again without $1. To use yours, first make sure that \
the app never ran with the stored key, then replace it in that file by hand."
}

refuse_unknown_key() {
  die "$1: $2 does not hold this key, and an existing server is not given one here. Nothing was changed. Run the \
command again without $1. If the data of this server needs it, first add it to that file by hand."
}

# NAME ONE OTHER: the app reads these keys in both base64 alphabets (+/ or -_), so two spellings can be one key.
same_key() {
  local one="$2" other="$3"
  case "$1" in
    API_CLIENT_ENC_KEY|AUDIT_MAC_MASTER_KEY|PII_*|ACCOUNT_PII_*)
      one="${one%=}"; one="${one//+/-}"; one="${one//\//_}"; other="${other%=}"; other="${other//+/-}"; other="${other//\//_}" ;;
  esac
  [[ "$one" == "$other" ]]
}

# The value of NAME in FILE, to compare it with the given one.
stored_key() { env_file_value "$1" "$2" || { echo "$1 was not compared, and nothing was changed. You can also run the command again without $1." >&2; return 65; }; }

# NAME was given, and FILE is the only place that may hold it: the same key goes on, any other one is refused.
check_stored_key() {
  local stored
  stored="$(stored_key "$1" "$2")" || return
  ! same_key "$1" "$stored" "${!1}" || return 0
  [[ -n "$stored" ]] || refuse_unknown_key "$1" "$2"
  refuse_other_stored_key "$1" "$2"
}

# NAME FILE VALUES: the region and the endpoint say nothing where no key is in AWS KMS: FILE has no key id, VALUES no broker.
kms_place_unused() {
  local ids; [[ "$1" == PII_AWS_KMS_REGION || "$1" == PII_AWS_KMS_ENDPOINT_URL ]] && [[ "$3" != *KEY_BROKER=aws_kms* ]] || return 1
  [[ ! -f "$2" ]] || { ids="$(env_file_value PII_AWS_KMS_KEY_ID "$2" 2>/dev/null)" \
    && ids+="$(env_file_value ACCOUNT_PII_AWS_KMS_KEY_ID "$2" 2>/dev/null)" && [[ -z "$ids" ]]; }
}

# One of FILE_ONLY_NAMES in the shell must be in FILE already: dropped without a word, the server would go on with another
# key. With "saved" as the second word, setup and update may add the two ACCOUNT_ ones to a FILE that has none.
check_file_only_names() {
  local name stored wrong=''
  for name in "${FILE_ONLY_NAMES[@]}"; do
    [[ -n "${!name:-}" ]] && ! kms_place_unused "$name" "$1" "KEY_BROKER=${PII_KEY_BROKER:-} KEY_BROKER=${ACCOUNT_PII_KEY_BROKER:-}" || continue
    stored=''
    if [[ -f "$1" ]] && env_file_has "$name" "$1"; then stored="$(stored_key "$name" "$1")" || return
    elif [[ "${2:-}" == saved && "$name" == ACCOUNT_* ]]; then continue; fi
    [[ "$name" != *_KEY_BROKER ]] || stored="${stored:-local}"
    [[ "$stored" == "${!name}" ]] || wrong+="${wrong:+, }$name"
  done
  [[ -n "$wrong" ]] || return 0
  echo "Set in this shell, but not the same in $1: $wrong. Only that file counts for these settings. If this server uses \
the value from the shell, put it into the file; otherwise run the command again without it. Nothing was changed." >&2
  return 64
}

# FILE belongs to a server that is given no key here: each one in the shell must be the stored one.
check_only_stored_keys() {
  local name
  check_file_only_names "$1" || die 'The settings are unchanged.'
  for name in "${SAVED_KEY_NAMES[@]}"; do
    [[ -z "${!name:-}" ]] || check_stored_key "$name" "$1" || return
  done
}

refuse_single_box_layer() {
  [[ "$1" == single ]] || return 0
  cat >&2 <<'MESSAGE'
The single-box install shape (one all-in-one container) was removed and its image
is no longer published. Switch this install to standard containers using the
CURRENTLY INSTALLED scripts, then retry:

  bash scripts/spaceworks-compose.sh bundled stop app
  bash scripts/spaceworks-compose.sh bundled rm -f app
  printf 'none\n' > .spaceworks-layer
  bash scripts/spaceworks-compose.sh bundled up -d

Then re-run the update. Data in the database and storage volumes is unchanged.
See docs/update-recovery.md.
MESSAGE
  return 64
}

# One saved setting, exactly as Compose reads it (installer/env-file.sh); never sourced as shell code.
deployment_value() { env_file_value "$1" "${STATIC_ENV:-${SPACEWORKS_STATIC_ENV_FILE:-$ROOT/.env}}"; }

bundled_scanner_selected() {
  [[ ",$(deployment_value COMPOSE_PROFILES)," == *,clamav,* ]]
}

# Seconds to wait for the containers. The scanner alone may need its 6-minute start_period.
start_wait_seconds() { if bundled_scanner_selected; then echo 600; else echo 300; fi; }

append_deployment_layers() {
  local layer="$1" prefix="$2"
  local frontend storage database redis tunnel_port
  frontend="$(deployment_value SPACEWORKS_RUN_FRONTEND)"
  storage="$(deployment_value SPACEWORKS_STORAGE)"
  database="$(deployment_value SPACEWORKS_DATABASE)"
  redis="$(deployment_value SPACEWORKS_REDIS)"
  tunnel_port="$(deployment_value CONTROL_PLANE_TUNNEL_PORT)"
  [[ -z "$frontend" || "$frontend" == yes || "$frontend" == no ]] || { echo 'SPACEWORKS_RUN_FRONTEND must be yes or no.' >&2; return 64; }
  [[ -z "$storage" || "$storage" == bundled || "$storage" == external ]] || { echo 'SPACEWORKS_STORAGE must be bundled or external.' >&2; return 64; }
  [[ -z "$database" || "$database" == bundled || "$database" == external ]] || { echo 'SPACEWORKS_DATABASE must be bundled or external.' >&2; return 64; }
  [[ -z "$redis" || "$redis" == bundled || "$redis" == external || "$redis" == none ]] || { echo 'SPACEWORKS_REDIS must be bundled, external or none.' >&2; return 64; }
  DEPLOYMENT_SUFFIX=''
  if [[ "$frontend" == no ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.api-only.yml")
    DEPLOYMENT_SUFFIX+='-api-only'
    if [[ "$layer" == *tls || "$layer" == *saas ]]; then
      COMPOSE_FILES+=("$prefix/docker/compose.api-only-edge.yml")
    fi
  fi
  if [[ "$storage" == external ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.external-storage.yml")
    DEPLOYMENT_SUFFIX+='-external-storage'
  fi
  if [[ "$database" == external ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.external-db.yml")
    DEPLOYMENT_SUFFIX+='-external-db'
  fi
  if [[ "$redis" == external ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.external-redis.yml")
    DEPLOYMENT_SUFFIX+='-external-redis'
  fi
  # No Redis at all (cron mode): drops redis and the worker; beat becomes a scheduler loop. Decision 43's
  # HTTP tick stays free-profile only, so this overlay never sets that profile.
  if [[ "$redis" == none ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.no-redis.yml")
    DEPLOYMENT_SUFFIX+='-no-redis'
  fi
  if bundled_scanner_selected; then
    COMPOSE_FILES+=("$prefix/docker-compose.scanner.yml")
    DEPLOYMENT_SUFFIX+='-clamav'
  fi
  control_plane_settings_valid "$layer" || return 64
  if [[ -n "$tunnel_port" && "$layer" == *tls ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.control-tunnel.yml")
    DEPLOYMENT_SUFFIX+='-control-tunnel'
  fi
  cloudflare_tunnel_settings_valid "$layer" || return 64
  if [[ "$(deployment_value SPACEWORKS_TUNNEL)" == cloudflare ]]; then
    COMPOSE_FILES+=("$prefix/docker/compose.cloudflared.yml")
    DEPLOYMENT_SUFFIX+='-cloudflared'
  fi
}

# Cloudflare Tunnel rides on the Caddy (tls) edge and publishes no port, so it refuses anything that
# would expose /control/ or open a listener beside it. Selected by SPACEWORKS_TUNNEL=cloudflare in .env.
cloudflare_tunnel_settings_valid() {
  local layer="$1" tunnel token
  tunnel="$(deployment_value SPACEWORKS_TUNNEL)"
  [[ -n "$tunnel" ]] || return 0
  [[ "$tunnel" == cloudflare ]] || { echo 'SPACEWORKS_TUNNEL must be cloudflare or empty.' >&2; return 64; }
  [[ "$layer" == *tls ]] || { echo 'SPACEWORKS_TUNNEL=cloudflare needs the automatic-HTTPS (tls) layer.' >&2; return 64; }
  token="$(deployment_value CLOUDFLARE_TUNNEL_TOKEN)"
  [[ "$token" =~ ^[A-Za-z0-9+/=_-]{20,}$ ]] || { echo 'CLOUDFLARE_TUNNEL_TOKEN in .env must be the tunnel token from the Cloudflare dashboard.' >&2; return 64; }
  [[ "$(deployment_value CONTROL_PLANE_PROXY)" != true ]] || { echo 'The control panel is never reached through the Cloudflare Tunnel: set CONTROL_PLANE_PROXY=false.' >&2; return 64; }
  [[ -z "$(deployment_value CONTROL_PLANE_TUNNEL_PORT)" ]] || { echo 'Clear CONTROL_PLANE_TUNNEL_PORT: the Cloudflare Tunnel option publishes no port on this server.' >&2; return 64; }
}

control_plane_port_reserved() {
  local port="$1" reserved
  for reserved in "$(deployment_value TLS_HTTP_PORT)" "$(deployment_value TLS_HTTPS_PORT)" \
    "$(deployment_value MINIO_API_PORT)" "$(deployment_value MINIO_CONSOLE_PORT)" 80 443 9000 9001; do
    [[ "$port" != "$reserved" ]] || return 0
  done
  return 1
}

# Caddy imports control-plane-<value>.caddy and import paths are globs, so `*` would load both
# files: only the exact enum may reach Compose. A tunnel port that shadows a published edge or
# storage port would take that listener down when Caddy is recreated.
control_plane_settings_valid() {
  local layer="$1" proxy port
  proxy="$(deployment_value CONTROL_PLANE_PROXY)"
  [[ -z "$proxy" || "$proxy" == true || "$proxy" == false ]] || { echo 'CONTROL_PLANE_PROXY must be true or false.' >&2; return 64; }
  port="$(deployment_value CONTROL_PLANE_TUNNEL_PORT)"
  [[ -n "$port" && "$layer" == *tls ]] || return 0
  if [[ ! "$port" =~ ^[1-9][0-9]{0,4}$ ]] || (( port > 65535 )); then
    echo 'CONTROL_PLANE_TUNNEL_PORT must be a port from 1 to 65535 without leading zeros.' >&2
    return 64
  fi
  if control_plane_port_reserved "$port"; then
    echo "CONTROL_PLANE_TUNNEL_PORT $port is already a published HTTP, HTTPS or storage port." >&2
    return 64
  fi
}

require_tunnel_engine() {
  # The installer passes the version it read as its own Docker identity (root or docker group).
  local version="${1-}" major
  [[ $# -gt 0 ]] || version="$(docker version --format '{{.Server.Version}}' 2>/dev/null)" || version=''
  major="${version%%.*}"
  if [[ ! "$major" =~ ^[0-9]+$ ]] || (( 10#$major < 28 )); then
    echo 'The control-plane SSH tunnel needs Docker Engine 28 or newer (older engines expose 127.0.0.1-published ports to neighbouring hosts). Upgrade Docker or clear CONTROL_PLANE_TUNNEL_PORT.' >&2
    return 64
  fi
}

# Service sets follow the saved topology, including on updates and recovery.
deployment_services() {
  local layer="${SPACEWORKS_COMPOSE_LAYER:-}" frontend
  if [[ -z "$layer" && -f "$ROOT/.spaceworks-layer" ]]; then
    layer="$(tr -d '[:space:]' < "$ROOT/.spaceworks-layer")"
  fi
  refuse_single_box_layer "$layer" || return $?
  APP_SERVICE=backend
  WORKER_SERVICES=(worker beat live)
  IMAGE_SERVICES=(orchestration-init migrate orchestration-ready backend live worker beat)
  ROLLBACK_SERVICES=(backend live worker beat)
  RUN_ONCE_SERVICES=(orchestration-init migrate orchestration-ready)
  if [[ "$(deployment_value SPACEWORKS_REDIS)" == none ]]; then
    # Cron mode parks the worker (docker/compose.no-redis.yml); naming it would start it with no broker.
    WORKER_SERVICES=(beat live)
    IMAGE_SERVICES=(orchestration-init migrate orchestration-ready backend live beat)
    ROLLBACK_SERVICES=(backend live beat)
  fi
  if bundled_scanner_selected; then
    IMAGE_SERVICES+=(clamav)
  fi
  if [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" == no ]]; then
    IMAGE_SERVICES+=(api-edge)
    ROLLBACK_SERVICES+=(api-edge)
  else
    IMAGE_SERVICES+=(frontend)
    ROLLBACK_SERVICES+=(frontend)
  fi
  [[ "$(deployment_value SPACEWORKS_STORAGE)" == external ]] || RUN_ONCE_SERVICES+=(createbuckets)
}

# New settings would be mixed with half-replaced server files. After a failed update that went back to the
# old app by itself (step "reverted") they are fine.
refuse_unfinished_update() {
  [[ -e "$ROOT/.spaceworks-update-pending" ]] || return 0
  [[ "$(cut -d ' ' -f 2 "$ROOT/.spaceworks-update-pending")" != reverted ]] || return 0
  echo 'An update did not finish. Run the update again first: it goes on where it stopped (docs/update-recovery.md).' >&2
  return 64
}

# An import, a rollback or a restore that was cut off leaves the app stopped on purpose: starting it would
# let people write to a half-replaced database. IMAGE is a local backend image. Callers hold both locks.
refuse_unfinished_recovery() {
  local image="$1" marker status=0
  for marker in .spaceworks-import-pending.json:'an import' .spaceworks-transition.json:'an upgrade' .spaceworks-rollback-active:'a rollback'; do
    [[ ! -e "$ROOT/${marker%%:*}" && ! -L "$ROOT/${marker%%:*}" ]] \
      || { echo "The app is stopped because ${marker##*:} did not finish. Finish it first: docs/update-recovery.md." >&2; return 64; }
  done
  # Only root can look into a restore's private folder.
  docker run --rm --user 0:0 --network none --read-only -v "$OPS_DIR:/ops:ro" --entrypoint python "$image" -c \
    'import glob, sys; sys.exit(3 if glob.glob("/ops/work/restore-*/destructive-started") else 0)' || status=$?
  [[ "$status" != 3 ]] \
    || { echo 'The app is stopped because a restore did not finish. Finish it first: docs/runbooks/restore.md.' >&2; return 64; }
  return "$status"
}

# The address and curl options that reach this deployment's own front door from the server itself.
control_plane_probe_target() {
  local layer="${1:-${LAYER:-none}}" domain port
  domain="$(deployment_value PUBLIC_DOMAIN)"
  if [[ "$layer" == *saas ]]; then
    # docker/compose.saas.yml always publishes 443, and the platform's own name has a site block of its own.
    domain="$(deployment_value PLATFORM_DOMAIN)"
    printf '%s\n' "https://$domain:443" --resolve "$domain:443:127.0.0.1" -k
    return 0
  fi
  if [[ "$layer" == *tls ]]; then
    port="$(deployment_value TLS_HTTPS_PORT)"; port="${port:-443}"
    printf '%s\n' "https://$domain:$port" --resolve "$domain:$port:127.0.0.1" -k
    return 0
  fi
  # API-only installs publish the api-edge listener (API_PORT), not the website's.
  if [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" == no ]]; then
    port="$(deployment_value API_PORT)"
  else
    port="$(deployment_value HTTP_PORT)"
  fi
  if [[ "$layer" != single && "$(deployment_value ENABLE_HTTPS)" == true ]]; then
    printf '%s\n' "http://127.0.0.1:${port:-80}" -H "Host: $domain" -H 'X-Forwarded-Proto: https'
  else
    printf '%s\n' "http://127.0.0.1:${port:-80}" -H 'Host: 127.0.0.1'
  fi
}
