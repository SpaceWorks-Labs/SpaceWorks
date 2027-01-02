#!/usr/bin/env bash
# Daily host maintenance entrypoint; serializes with every backup/update/restore.
# The timer starts it through the protected launcher, so root never runs a file the install's user can change.
set +x
set -euo pipefail
RESTORE_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$RESTORE_SCRIPT_DIR/.." && pwd)}"
cd "$ROOT"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT"
if (( EUID == 0 )) && [[ -z "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" && "$(uname -s)" == Linux && "$(stat -c %u -- "$ROOT")" != 0 ]]; then
  launcher=/usr/local/lib/spaceworks/recovery/run.py
  [[ -f "$launcher" && ! -L "$launcher" ]] || { echo 'Run the matching verified installer to provision protected recovery tools.' >&2; exit 64; }
  exec python3 -I "$launcher" retention "$ROOT" "$@"
fi
if (( EUID == 0 )); then
  helper="$RESTORE_SCRIPT_DIR/installer/restore-owner.sh"
  path="$helper"; while :; do
    [[ ! -L "$path" && "$(stat -c %u -- "$path")" == 0 ]] && (( !(8#$(stat -c %a -- "$path") & 022) )) || exit 64
    [[ "$path" != / ]] || break; path="$(dirname "$path")"
  done
  [[ -f "$helper" && "$(stat -c %h -- "$helper")" == 1 ]] || exit 64
fi
source "$RESTORE_SCRIPT_DIR/installer/restore-owner.sh"
require_restore_root "$RESTORE_SCRIPT_DIR/installer/retention-run.sh" "$@"
require_trusted_restore_helpers "$RESTORE_SCRIPT_DIR" installer/retention-run.sh
source "$RESTORE_SCRIPT_DIR/installer/host-paths.sh"
resolve_host_paths
COMPOSE=("$RESTORE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
source "$RESTORE_SCRIPT_DIR/compose-deployment.sh"
deployment_services
exec 9>"$OPS_DIR/operation.lock"
flock -n 9 || exit 0
for marker in .spaceworks-import-pending.json .spaceworks-transition.json; do
  [[ ! -e "$ROOT/$marker" && ! -L "$ROOT/$marker" ]] || exit 0
done
source "$RESTORE_SCRIPT_DIR/installer/retention.sh"
expire_recovery_batches "$RESTORE_SCRIPT_DIR" "$ROOT"
expire_recovery_batches "$RESTORE_SCRIPT_DIR" "$OPS_DIR"
