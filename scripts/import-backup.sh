#!/usr/bin/env bash
# Import a downloaded full-deployment archive, record intent, then run disaster restore.
set +x
set -euo pipefail
umask 077

# Resolve caller paths before either the root launcher or this script changes directory.
if [[ -n "${1:-}" && "$1" != /* && "$1" != --recover-environment ]]; then
  set -- "$PWD/$1" "${@:2}"
fi
if [[ -n "${BACKUP_AGE_IDENTITY_FILE:-}" && "$BACKUP_AGE_IDENTITY_FILE" != /* ]]; then
  # -s: make it absolute without resolving links, so a link planted in ops/work stays in ops/work.
  BACKUP_AGE_IDENTITY_FILE="$(realpath -ms -- "$BACKUP_AGE_IDENTITY_FILE")"
  export BACKUP_AGE_IDENTITY_FILE
fi

RESTORE_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$RESTORE_SCRIPT_DIR/.." && pwd)}"
cd "$ROOT"
ROOT="$(pwd -L)"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT"
if (( EUID == 0 )) && [[ -z "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" && "$(uname -s)" == Linux && "$(stat -c %u -- "$ROOT")" != 0 ]]; then
  launcher=/usr/local/lib/spaceworks/recovery/run.py
  [[ -f "$launcher" && ! -L "$launcher" ]] || { echo 'Run the matching verified installer to provision protected recovery tools.' >&2; exit 64; }
  exec python3 -I "$launcher" import-backup "$ROOT" "$@"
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
require_restore_root "$RESTORE_SCRIPT_DIR/import-backup.sh" "$@"
require_trusted_restore_helpers "$RESTORE_SCRIPT_DIR" import-backup.sh installer/import-environment.sh \
  setup-host-orchestration.sh installer/setup-lock.sh installer/import-journal.py \
  installer/record-snapshot.py installer/merge-continuity.py installer/root-files.py configure-compose-wrapper.py restore.sh
COMPOSE=("$RESTORE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
source "$RESTORE_SCRIPT_DIR/installer/host-paths.sh"
resolve_host_paths || exit $?
source "$RESTORE_SCRIPT_DIR/compose-deployment.sh"
deployment_services
# The keys come from the archive, never from the shell; restore.sh at the end sees none either. A backup or KMS setting
# is in no archive, so one that only the shell has is refused.
check_file_only_names "$ROOT/.env" || exit $?
unset "${SAVED_KEY_NAMES[@]}" "${FILE_ONLY_NAMES[@]}"
source "$RESTORE_SCRIPT_DIR/installer/import-environment.sh"
OPS_WORK_DIR="$OPS_DIR/work"
IDENTITY_FILE="${BACKUP_AGE_IDENTITY_FILE:-$OPS_WORK_DIR/age-identity.txt}"
SOURCE="${1:-}"
USERNAME="${2:-}"
EXPECTED_SHA256="${3:-}"

die() { printf '[Space Works backup import] ERROR: %s\n' "$*" >&2; exit 1; }
if [[ "$SOURCE" != --recover-environment ]]; then
  [[ -n "$SOURCE" && -n "$USERNAME" ]] \
    || die "Usage: scripts/import-backup.sh <archive.tar.age> <target-superadmin-username> [expected-sha256] (or --recover-environment)"
  [[ -f "$SOURCE" ]] || die "Archive not found: $SOURCE"
  identity_file_canonical "$IDENTITY_FILE" && [[ -f "$IDENTITY_FILE" ]] || die 'The age identity is missing or not canonical.'
fi
[[ -d "$OPS_DIR" && ! -L "$OPS_WORK_DIR" ]] || die 'The operation directory is missing or redirected.'
command -v flock >/dev/null 2>&1 || die "flock is required."
[[ "$(uname -s)" == Linux ]] || die 'Backup import/restore requires Linux or WSL2.'

exec 9>"$OPS_DIR/operation.lock"
flock -n 9 || die "Another backup, restore, verification, or update is running."
if [[ "$SOURCE" == --recover-environment ]]; then
  recover_import_environment || die 'Interrupted continuity installation requires private recovery.'
  exit 0
fi
[[ ! -e "$ROOT/.spaceworks-import-pending.json" && ! -L "$ROOT/.spaceworks-import-pending.json" ]] \
  || die 'Recover the interrupted environment first with scripts/import-backup.sh --recover-environment, then retry the signed archive.'
source "$RESTORE_SCRIPT_DIR/installer/capacity.sh"
require_operation_capacity import "$SOURCE" || die 'Insufficient measured import capacity; no archive copied.'
[[ -f .env ]] || die "The target deployment has no .env file to receive continuity secrets."
WORK="$(mktemp -d "$OPS_WORK_DIR/import-XXXXXXXX")"
CONTAINER_WORK="${WORK/$OPS_WORK_DIR/\/var\/lib\/spaceworks\/ops\/work}"
# A key inside ops/work is uid 10001's file: root never opens it, age reads it in the container.
IMPORT_IDENTITY="$CONTAINER_WORK/import-identity"
[[ "$IDENTITY_FILE" != "$OPS_WORK_DIR/"* ]] || IMPORT_IDENTITY="/var/lib/spaceworks/ops/work/${IDENTITY_FILE#"$OPS_WORK_DIR/"}"
IMPORT_PRIVATE=""; registration_output=""
cleanup() {
  local status=$?
  trap - EXIT
  work_path remove "${WORK##*/}/import-identity" || true
  if ! rollback_import_environment; then
    # A failed registration keeps its private diagnostic file.
    [[ -n "$registration_output" ]] || remove_import_private
    echo "Import recovery requires the private state in $WORK; writers remain stopped." >&2
    exit 1
  fi
  remove_import_private
  rm -rf -- "$WORK"
  exit "$status"
}
trap cleanup EXIT
rm -rf -- "$OPS_DIR"/import-private.*  # left by an import that was killed; the lock is held
prepare_import_private || die 'Could not prepare the private import directory.'
# Every file the container needs (archive, and a key copy only for a key outside ops/work)
# is written now, while $WORK is still the caller's 0700 directory, then handed to uid 10001
# once; root never writes into it again. ops/work itself belongs to uid 10001, which
# could swap $WORK for a symlink, so the copies go through a cwd pinned to the exact
# directory mktemp made (same inode, still the caller's own). The .env never goes there.
( cd -P -- "$WORK" && [[ "$(stat -c %d:%i -- .)" == "$(stat -c %d:%i -- "$WORK")" ]] \
    && [[ "$(stat -c %u -- .)" == "$(id -u)" ]] \
    && cp -- "$SOURCE" archive.tar.age \
    && { [[ "$IDENTITY_FILE" == "$OPS_WORK_DIR/"* ]] || install -m 600 -- "$IDENTITY_FILE" import-identity; } ) \
  || die 'Could not prepare the private import directory.'
if [[ "$(id -u)" == "0" ]]; then
  chown -R 10001:10001 "$WORK"
fi
"${COMPOSE[@]}" exec -T backend age -d \
  -i "$IMPORT_IDENTITY" \
  -o "$CONTAINER_WORK/archive.tar" "$CONTAINER_WORK/archive.tar.age"
work_path remove "${WORK##*/}/import-identity"
require_operation_capacity import "$WORK/archive.tar.age" "$WORK/archive.tar" \
  || die 'Insufficient measured archive extraction capacity.'
"${COMPOSE[@]}" exec -T backend python - \
  "$CONTAINER_WORK/archive.tar" "$CONTAINER_WORK/manifest.json" \
  "$CONTAINER_WORK/keys-env.json" <<'PY'
import pathlib
import sys
import tarfile

archive, manifest_output, keys_output = map(pathlib.Path, sys.argv[1:])
with tarfile.open(archive, mode="r:") as bundle:
    members = {}
    for member in bundle:
        name = member.name.removeprefix("./")
        if name not in {"manifest.json", "keys/env.json"}:
            continue
        if name in members:
            raise SystemExit("The archive repeats a metadata member.")
        members[name] = member
    for name, output in (("manifest.json", manifest_output), ("keys/env.json", keys_output)):
        member = members.get(name)
        limit = 64 * 1024 * 1024 if name == "manifest.json" else 1024 * 1024
        if member is None or not member.isfile() or member.issparse() or not 0 <= member.size <= limit:
            raise SystemExit(f"The archive has no regular {name} member.")
        source = bundle.extractfile(member)
        if source is None:
            raise SystemExit(f"The archive member {name} cannot be read.")
        with source:
            output.write_bytes(source.read(limit + 1))
PY

preflight_args=(
  --encrypted-file "$CONTAINER_WORK/archive.tar.age"
  --bundle "$CONTAINER_WORK/archive.tar"
  --manifest "$CONTAINER_WORK/manifest.json"
  --continuity-secrets "$CONTAINER_WORK/keys-env.json"
)
if [[ -n "$EXPECTED_SHA256" ]]; then
  preflight_args+=(--expected-sha256 "$EXPECTED_SHA256")
fi
"${COMPOSE[@]}" run --rm --no-deps -T backend \
  --role management python manage.py preflight_backup_import "${preflight_args[@]}"

# The container only validates the archive's keys and prints them; it never sees or writes
# the .env. Root merges exactly the pinned continuity names into a root-made copy.
CONTINUITY_JSON="$IMPORT_PRIVATE/continuity.json"
CONTINUITY_ENV="$IMPORT_PRIVATE/merged.env"
root_file read .env > "$IMPORT_PRIVATE/current.env" || die 'The deployment settings file is not a private regular file; import refused.'
"${COMPOSE[@]}" exec -T backend python - "$CONTAINER_WORK/keys-env.json" > "$CONTINUITY_JSON" <<'PY'
import json
from pathlib import Path
import sys

try:
    from apps.backup.continuity import validate_continuity_secrets
except ImportError:
    raise SystemExit("The matching release continuity schema is unavailable; import refused.") from None
values = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
try:
    values = validate_continuity_secrets(values)
except (ValueError, TypeError):
    raise SystemExit("Archive continuity is incompatible. Recover the original station pepper and matching keys; never generate replacement archive keys.") from None
print(json.dumps(values))
PY
python3 -I "$RESTORE_SCRIPT_DIR/installer/merge-continuity.py" "$IMPORT_PRIVATE/current.env" "$CONTINUITY_JSON" "$CONTINUITY_ENV" \
  || die 'A continuity secret cannot be represented safely in the Compose environment; import refused.'
install_import_environment || die 'Continuity installation failed; restoring the previous environment and topology.'
rm -f -- "$CONTINUITY_JSON" "$CONTINUITY_ENV"
printf '[Space Works backup import] Continuity installed; private recovery environment: %s.\n' "$env_backup"

import_args=(
  --username "$USERNAME"
  --encrypted-file "$CONTAINER_WORK/archive.tar.age"
  --bundle "$CONTAINER_WORK/archive.tar"
  --manifest "$CONTAINER_WORK/manifest.json"
  --continuity-secrets "$CONTAINER_WORK/keys-env.json"
)
if [[ -n "$EXPECTED_SHA256" ]]; then
  import_args+=(--expected-sha256 "$EXPECTED_SHA256")
fi
# No writer may continue on a possibly mixed DB/key generation after registration.
"${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}"
python3 "$RESTORE_SCRIPT_DIR/installer/import-journal.py" seal "$ROOT" "$OPS_DIR"
import_env_ambiguous=1
registration_output="$IMPORT_PRIVATE/registration.log"
if ! "${COMPOSE[@]}" run --rm --no-deps -T backend --role management python manage.py import_backup_archive \
  "${import_args[@]}" > "$registration_output" 2>&1; then
  die "Restore registration failed. Private diagnostic file: $registration_output. Keep writers stopped and inspect the retained recovery journals."
fi
restore_id="$(tail -n 1 "$registration_output" | tr -d '\r')"
[[ "$restore_id" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]] || die "The app did not record a restore intent."
python3 "$RESTORE_SCRIPT_DIR/installer/import-journal.py" registered "$ROOT" "$OPS_DIR" "$restore_id"
rm -f -- "$registration_output"; registration_output=""
flock -u 9
exec 9>&-
bash "$RESTORE_SCRIPT_DIR/restore.sh" "$restore_id"
exec 9>"$OPS_DIR/operation.lock"
flock -n 9 || die 'Another operation started before import completion; retain the private continuity journal.'
"${COMPOSE[@]}" run --rm --no-deps -T backend --role management python -c \
  "$(cat "$RESTORE_SCRIPT_DIR/installer/restore-terminal.py")" "$restore_id" >/dev/null \
  || die 'Terminal restore completion could not be proven; retain the sealed import journal.'
python3 "$RESTORE_SCRIPT_DIR/installer/import-journal.py" clear "$ROOT" "$OPS_DIR"
import_env_applied=0
source "$RESTORE_SCRIPT_DIR/installer/retention.sh"
seal_recovery_batch "$RESTORE_SCRIPT_DIR" "$ROOT" restored "$ROOT/$env_backup" \
  || echo 'Environment backup retained without automatic expiry: terminal receipt could not be sealed.' >&2
expire_recovery_batches "$RESTORE_SCRIPT_DIR" "$ROOT" "$ROOT/$env_backup"
trap - EXIT
remove_import_private
rm -rf -- "$WORK"
