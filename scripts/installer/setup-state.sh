#!/usr/bin/env bash
# Setup checkpoints and compatibility keys; operation.lock must be held by caller.
source "$(dirname "${BASH_SOURCE[0]}")/restore-key.sh"

checkpoint_install() {
  [[ ! -f "$ROOT/.spaceworks-version" ]] || return 0
  [[ -f "$ROOT/.spaceworks-install.json" ]] || return 0
  python3 "$ROOT/scripts/installer/state.py" phase --root "$ROOT" \
    --repository "$SPACEWORKS_REPOSITORY" --release "$MAKERSPACE_IMAGE_TAG" --phase "$1"
}

ensure_station_pepper() {
  local pepper
  if [[ "$(uname -s)" == Linux && "${SPACEWORKS_OPERATION_LOCK_HELD:-0}" != 1 ]]; then
    die 'Station continuity backfill requires the held host operation lock.'
  fi
  if env_file_has EVENT_STATION_PIN_PEPPER "$ROOT/.env"; then
    pepper="$(deployment_value EVENT_STATION_PIN_PEPPER)"
    [[ ${#pepper} -ge 32 && "$pepper" != *$'\n'* ]] || die 'Existing station pepper is invalid; recover its original value rather than rotating it.'
  else
    pepper="$(rand_key 50)" && env_file_update "$ROOT/.env" "EVENT_STATION_PIN_PEPPER=$pepper" || die 'Could not save the station pepper.'
    checkpoint_install environment
    [[ "${1:-refresh}" == no-refresh ]] || refresh_compose_config
  fi
}

# Print the public half of the platform key at $1 in the app container. A key made by an interrupted
# run is used as it is, never replaced; a new one gets its name only when it is complete.
ensure_platform_key() {
  local public
  public="$(${COMPOSE[@]+"${COMPOSE[@]}"} exec -T "$APP_SERVICE" sh -c '
set -eu
umask 077
if [ ! -e "$1" ]; then
  rm -f "$1.new"
  age-keygen -o "$1.new"
  sync "$1.new"
  mv "$1.new" "$1"
fi
age-keygen -y "$1"' sh "$1" | tr -d '\r\n')" || return
  [[ "$public" =~ ^age1[0-9a-z]{58}$ ]] || { echo 'The platform key file has no usable public key.' >&2; return 1; }
  printf '%s' "$public"
}

save_bootstrap_credential() {
  [[ "${GEN_PASS:-0}" == 1 ]] || return 0
  SETUP_BOOTSTRAP_PASSWORD="$ADMINPASS" SETUP_BOOTSTRAP_USER="$ADMINUSER" \
    python3 "$ROOT/scripts/installer/credential.py" "$ROOT/.spaceworks-bootstrap-credential.json"
}
