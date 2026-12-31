#!/usr/bin/env bash
# Destructive restore executes only root-owned, protected host code.
require_trusted_restore_helpers() {
  local scripts="$1" path owner mode links helper; shift
  path="$scripts"
  while :; do
    if [[ ! -d "$path" || -L "$path" ]] || ! read -r owner mode < <(stat -c '%u %a' -- "$path") \
      || [[ "$owner" != 0 ]] || (( 8#$mode & 022 )); then
      echo 'Restore requires a root-owned, protected host code directory.' >&2
      exit 64
    fi
    [[ "$path" != / ]] || break
    path="$(dirname "$path")"
  done
  for helper in "$@" spaceworks-compose.sh spaceworks-repository.sh compose-deployment.sh \
    validate-compose-wrapper.py installer/host-paths.sh installer/env-file.sh installer/capacity.sh installer/capacity.py \
    installer/capacity-metrics.py installer/external-restore-db.py installer/restore-terminal.py \
    installer/retention.sh installer/retention.py installer/retention-receipts.py installer/work-path.py; do
    path="$scripts/$helper"
    if [[ ! -f "$path" || -L "$path" ]] || ! read -r owner mode links < <(stat -c '%u %a %h' -- "$path") \
      || [[ "$owner:$links" != 0:1 ]] || (( 8#$mode & 022 )); then
      echo "Restore requires a root-owned, protected helper: $helper" >&2
      exit 64
    fi
  done
}

require_restore_root() {
  # As in install-owner.sh.
  export SPACEWORKS_STATIC_ENV_FILE="$ROOT/.env"
  local entrypoint="$1"; shift
  [[ "$(uname -s)" == Linux ]] || {
    echo 'Destructive restore/import requires Linux or WSL2.' >&2; exit 64;
  }
  if [[ "$(id -u)" != 0 ]]; then
    command -v sudo >/dev/null 2>&1 || { echo 'Run this restore/import with sudo as root.' >&2; exit 64; }
    if [[ "$(stat -c %u -- "$ROOT")" != 0 && ( "$entrypoint" == */restore.sh || "$entrypoint" == */import-backup.sh || "$entrypoint" == */retention-run.sh ) ]]; then
      local command="${entrypoint##*/}"; command="${command%.sh}"
      exec sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py "${command%-run}" "$ROOT" "$@"
    fi
    local key forwarded=("SPACEWORKS_UPDATE_INSTALL_DIR=$ROOT")
    for key in SPACEWORKS_OPS_HOST_DIR SPACEWORKS_HOST_STATE_DIR \
      SPACEWORKS_COMPOSE_LAYER SPACEWORKS_COMPOSE_BUILD_LAYER SPACEWORKS_REPOSITORY \
      MAKERSPACE_IMAGE_TAG MAKERSPACE_BACKEND_IMAGE BACKUP_AGE_IDENTITY_FILE SPACEWORKS_RESTORE_REPLACE; do
      [[ -z "${!key:-}" ]] || forwarded+=("$key=${!key}")
    done
    echo 'Continuing privileged restore/import as root using sudo.' >&2
    exec sudo env "${forwarded[@]}" bash "$entrypoint" "$@"
  fi
  (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4) )) || exit 64
  python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1 || {
    echo 'Privileged restore/import requires host Python 3.10+; prepare it with the current installer first.' >&2; exit 64;
  }
}
