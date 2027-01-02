#!/usr/bin/env bash
# Privileged host supervisor for an app-recorded Phase 5A restore intent.
set +x
set -euo pipefail
umask 077

RESTORE_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$RESTORE_SCRIPT_DIR/.." && pwd)}"
cd "$ROOT"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT"
if (( EUID == 0 )) && [[ -z "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" && "$(uname -s)" == Linux && "$(stat -c %u -- "$ROOT")" != 0 ]]; then
  launcher=/usr/local/lib/spaceworks/recovery/run.py
  [[ -f "$launcher" && ! -L "$launcher" ]] || { echo 'Run the matching verified installer to provision protected recovery tools.' >&2; exit 64; }
  exec python3 -I "$launcher" restore "$ROOT" "$@"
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
require_restore_root "$RESTORE_SCRIPT_DIR/restore.sh" "$@"
require_trusted_restore_helpers "$RESTORE_SCRIPT_DIR" restore.sh restore-database-ops.sh restore-database-identity.sh restore-database-identity.py installer/restore-work.sh installer/restore-private.sh installer/verify-archive-dump.py

COMPOSE=("$RESTORE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
source "$RESTORE_SCRIPT_DIR/spaceworks-repository.sh"
source "$RESTORE_SCRIPT_DIR/compose-deployment.sh"
deployment_services
source "$RESTORE_SCRIPT_DIR/installer/host-paths.sh"
resolve_host_paths || exit $?
RESTORE_ID="${1:-}"
# An outside database is only replaced on explicit confirmation (--replace or SPACEWORKS_RESTORE_REPLACE=1).
REPLACE_CONFIRMED=0
if [[ "${2:-}" == --replace ]]; then REPLACE_CONFIRMED=1; set -- "$1"; fi
[[ "${SPACEWORKS_RESTORE_REPLACE:-}" != 1 ]] || REPLACE_CONFIRMED=1
OPS_WORK_DIR="$OPS_DIR/work"
IDENTITY_FILE="${BACKUP_AGE_IDENTITY_FILE:-$OPS_WORK_DIR/age-identity.txt}"

say() { printf '[Space Works restore] %s\n' "$*"; }
die() { printf '[Space Works restore] ERROR: %s\n' "$*" >&2; exit 1; }
backend_stopped=0
RESTORE_CONTROL_TAG="${MAKERSPACE_IMAGE_TAG:-}"
control() {
  local control_tag="$RESTORE_CONTROL_TAG"
  MAKERSPACE_IMAGE_TAG="$control_tag" ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T backend \
    --role management python manage.py backup_control "$@"
}
[[ $# == 1 ]] || die "Usage: scripts/restore.sh <restore-uuid> [--replace]"
[[ "$RESTORE_ID" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]] || die "Usage: scripts/restore.sh <restore-uuid>"
RESTORE_ID="$(printf '%s' "$RESTORE_ID" | tr '[:upper:]' '[:lower:]')"
command -v docker >/dev/null 2>&1 || die "Docker is required."
[[ "$(uname -s)" == Linux ]] || die 'Destructive restore requires Linux or a WSL2 Linux shell.'
command -v flock >/dev/null 2>&1 || die "In-place restore must run under WSL2 (not native Git Bash/Windows). WSL2 supplies the Linux flock, AF_UNIX sockets, and root-owned-file trust semantics that fence destructive host orchestration; start Docker Desktop's WSL2 integration, open this install from a WSL2 shell, and rerun scripts/restore.sh there."
[[ -d "$OPS_DIR" ]] || die "$OPS_DIR is missing; run setup on this host first."
identity_file_canonical "$IDENTITY_FILE" && [[ -f "$IDENTITY_FILE" ]] || die "The age identity file is missing or not canonical: $IDENTITY_FILE"

exec 9>"$OPS_DIR/operation.lock"
flock -n 9 || die "Another backup, restore, verification, or update is running."
check_only_stored_keys "$ROOT/.env"
source "$RESTORE_SCRIPT_DIR/restore-database-ops.sh"
source "$RESTORE_SCRIPT_DIR/restore-database-identity.sh"
prove_restore_database
confirm_external_replace

WORK="$OPS_WORK_DIR/restore-$RESTORE_ID"
ARCHIVE="$WORK/archive.tar.age"
PLAIN="$WORK/archive.tar"
BUNDLE="$WORK/bundle"
JOURNAL="$WORK/swap-journal.jsonl"
source "$RESTORE_SCRIPT_DIR/installer/restore-private.sh"
CONTROL_RECORD="$WORK/restore-control.json"
DESTRUCTIVE_MARKER="$WORK/destructive-started"
source "$RESTORE_SCRIPT_DIR/installer/restore-work.sh"
validate_restore_workspace && prepare_restore_private || die 'Restore workspace is not an owned canonical path.'
mkdir -p -- "$WORK"
if [[ "$(id -u)" == "0" ]]; then
  chown -R 10001:10001 "$WORK"
fi

destructive=0
finished=0
workers_stopped=0
claimed=0
restart_allowed=1
quarantined=0
restart_workers() {
  if [[ "$workers_stopped" == 1 && "$restart_allowed" == 1 && "$quarantined" == 0 ]]; then
    ${COMPOSE[@]+"${COMPOSE[@]}"} up -d --no-deps "${WORKER_SERVICES[@]}" >/dev/null 2>&1
    workers_stopped=0
  fi
}
restart_backend() {
  if [[ "$backend_stopped" == 1 && "$restart_allowed" == 1 ]]; then
    ${COMPOSE[@]+"${COMPOSE[@]}"} up -d --no-deps "$APP_SERVICE" >/dev/null 2>&1
    backend_stopped=0
  fi
}
cleanup() {
  code=$?
  trap - EXIT
  set +e
  restore_work remove identity
  if [[ "$finished" == 0 ]]; then
    if [[ "$destructive" == 1 ]]; then
      restart_allowed=0
      say "Restore failed after database replacement; rolling objects and database back."
      control stage "$RESTORE_ID" rolling_back >/dev/null 2>&1 || true
      objects_rolled_back=0
      rollback_grants_ready=0
      if restore_db_rollback >/dev/null 2>&1 && reprovision_grants >/dev/null 2>&1 \
        && prove_restore_database >/dev/null 2>&1 && control rotate-context-generations "$RESTORE_ID" >/dev/null 2>&1; then
        rollback_grants_ready=1
        control rollback-objects "$RESTORE_ID" >/dev/null 2>&1 && objects_rolled_back=1
      fi
      if [[ "$rollback_grants_ready" == 1 && "$objects_rolled_back" == 1 ]]; then
        RESTORE_CONTROL_TAG="${MAKERSPACE_IMAGE_TAG:-}"
        control reconcile-journal "$RESTORE_ID" \
          --journal "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/swap-journal.jsonl" \
          >/dev/null 2>&1 && control fail "$RESTORE_ID" \
          --message "Privileged host restore failed; inspect the private operation journal." \
          >/dev/null 2>&1 && restart_allowed=1
        [[ "$restart_allowed" != 1 ]] || retain_rolled_back_restore || restart_allowed=0
      else
        say "Rollback database grants could not be reprovisioned; Django remains stopped."
        restart_allowed=0
      fi
    else
      if [[ ! -e "$DESTRUCTIVE_MARKER" && ! -L "$DESTRUCTIVE_MARKER" ]]; then
        validate_restore_workspace && rm -f -- "$ARCHIVE_DB" && restore_work remove archive.tar && restore_work remove-tree bundle \
          || say "Could not remove plaintext from $WORK; inspect the private restore workspace."
      fi
      if [[ "$claimed" == 1 ]]; then
        control pause "$RESTORE_ID" --message \
          "Privileged host restore paused before destructive work; rerun the supervisor." \
          >/dev/null 2>&1 || true
      fi
    fi
  fi
  restart_backend
  restart_workers
  exit "$code"
}
trap cleanup EXIT

if [[ -f "$DESTRUCTIVE_MARKER" ]]; then
  prior_metadata="$(control describe "$RESTORE_ID" 2>/dev/null | tail -n 1 || true)"
  prior_stage="$(printf '%s' "$prior_metadata" | sed -n 's/.*"stage": "\([a-z_]*\)".*/\1/p')"
  if [[ "$prior_stage" == "completed" || "$prior_stage" == "restored_quarantined" ]]; then
    reconcile_completed_restore_work || die 'Completed restore cleanup needs private recovery.'
    backend_stopped=1; workers_stopped=1; [[ "$prior_stage" != restored_quarantined ]] || quarantined=1
    say "A completed restore marker was reconciled; no rollback was required."
    exit 0
  fi
  [[ -s "$PRE_DB" ]] || die "Interrupted destructive restore lacks its protected pre-restore database dump. If an older release started it, finish it with that release; $WORK is kept."
  say "Interrupted destructive restore detected; restoring the pre-restore database and objects."
  "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" >/dev/null
  backend_stopped=1; workers_stopped=1; restart_allowed=0
  restore_db_rollback
  if ! reprovision_grants; then
    restart_allowed=0
    die "Interrupted rollback grants could not be reprovisioned; Django remains stopped."
  fi
  RESTORE_CONTROL_TAG="${MAKERSPACE_IMAGE_TAG:-}"
  control reconcile-journal "$RESTORE_ID" \
    --journal "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/swap-journal.jsonl" >/dev/null
  control rollback-objects "$RESTORE_ID" >/dev/null
  prove_restore_database
  control rotate-context-generations "$RESTORE_ID" >/dev/null || die 'Generation rotation failed; writers remain stopped.'
  control fail "$RESTORE_ID" --message \
    "Interrupted destructive restore was rolled back from the durable host journal." >/dev/null
  retain_rolled_back_restore || die 'Rolled-back work retained; terminal cleanup could not be proven.'
  restart_allowed=1
  restore_work remove destructive-started
  finished=1
  restart_backend
  restart_workers
  die "The interrupted restore was rolled back safely; inspect the failed operation before retrying."
fi

metadata="$(control describe "$RESTORE_ID" | tail -n 1)"
archive_id="$(printf '%s' "$metadata" | sed -n 's/.*"archive_id": "\([0-9a-f-]*\)".*/\1/p')"
kind="$(printf '%s' "$metadata" | sed -n 's/.*"kind": "\([a-z_]*\)".*/\1/p')"
requested_by="$(printf '%s' "$metadata" | sed -n 's/.*"requested_by": \([0-9]*\).*/\1/p')"
[[ -n "$archive_id" && -n "$kind" && -n "$requested_by" ]] || die "Could not read restore metadata."

backend_container="$(${COMPOSE[@]+"${COMPOSE[@]}"} ps -a -q "$APP_SERVICE")"
image_id="$(docker inspect --format '{{.Image}}' "$backend_container")"
oci_digest="$(docker image inspect --format '{{index .RepoDigests 0}}' "$image_id" 2>/dev/null || true)"
source "$RESTORE_SCRIPT_DIR/installer/capacity.sh"
require_operation_capacity restore || die 'Insufficient measured capacity before archive export.'
control export-archive "$RESTORE_ID" --output "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/archive.tar.age" >/dev/null
require_operation_capacity restore "$ARCHIVE" || die 'Insufficient capacity before archive decryption.'
# A key in ops/work is read by the container itself; an outside key is copied in from stdin, dropped after age.
stage_restore_identity
${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T backend --role management age -d \
  -i "$RESTORE_IDENTITY" \
  -o "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/archive.tar" \
  "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/archive.tar.age"
restore_work remove identity
require_operation_capacity restore "$ARCHIVE" "$PLAIN" || die 'Insufficient measured extraction/rollback capacity.'
restore_preflight() {
  control preflight "$RESTORE_ID" \
    --encrypted-file "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/archive.tar.age" \
    --decrypted-bundle "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/archive.tar" \
    --current-oci-digest "$oci_digest" "$@"
}
preflight_result="$(restore_preflight | tail -n 1)"
[[ "$preflight_result" == "preflight-ok" ]] || die "Restore preflight failed before extraction."
${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T backend --role management python - \
  "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/archive.tar" \
  "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/bundle" <<'PY'
import pathlib
import sys
import tarfile

archive, destination = map(pathlib.Path, sys.argv[1:])
with tarfile.open(archive, mode="r:") as bundle:
    bundle.extractall(destination, filter="data")
PY
[[ -s "$BUNDLE/manifest.json" && -s "$BUNDLE/database.dump" ]] \
  || die "The archive is missing its manifest or database dump."
secure_archive_database "$archive_id" "$image_id" \
  || die "The archive's database dump differs from its signature; nothing was changed. Rerun the restore; if it fails again, do not use this archive."
claim_result="$(control claim "$RESTORE_ID" | tail -n 1)"
[[ "$claim_result" == "claimed" || "$claim_result" == "resume" ]] \
  || die "Restore intent is not at a resumable pre-destructive stage."
claimed=1
[[ "$(restore_preflight --bundle "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/bundle" | tail -n 1)" == "preflight-ok" ]] \
  || die "The admitted legacy restore did not advance through preflight."

drain_seconds="$(control quiesce "$RESTORE_ID" | tail -n 1)"
[[ "$drain_seconds" =~ ^[0-9]+$ ]] || die "The app returned an invalid presign drain window."
"${COMPOSE[@]}" stop "${WORKER_SERVICES[@]}" >/dev/null
workers_stopped=1
say "Nobody can save changes now. Waiting up to $(( (drain_seconds + 59) / 60 )) minutes for uploads already under way; do not stop the restore."
sleep "$drain_seconds"

say "Taking the mandatory pre-restore database snapshot."
restore_db_snapshot
[[ -s "$PRE_DB" ]] || die "The pre-restore database snapshot is empty."

if [[ "$kind" == "rollback_in_place" ]]; then
  temp_db="spaceworks_restore_${RESTORE_ID//-/}"
  temp_db="${temp_db:0:60}"
  restore_db_scratch_load "$temp_db"
  reprovision_grants "$temp_db" || die "Grants could not be provisioned on the diff database; nothing destructive has run."
  say "Computing every-table diff in one live snapshot; choose before the console countdown expires."
  decision="$(control diff-wait "$RESTORE_ID" --archive-database-name "$temp_db" | tail -n 1)"
  restore_db_scratch_drop "$temp_db"
  [[ "$decision" != "abort" ]] || { finished=1; seal_terminal_restore_work aborted; say "Restore aborted without destructive effect."; exit 0; }
else
  decision="reset"
fi

control export-control "$RESTORE_ID" \
  --output "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/restore-control.json" \
  --decision "$decision" >/dev/null

printf '%s\n' "$RESTORE_ID" | write_restore_work_file destructive-started
sync -f -- "$OPS_WORK_DIR"
control stage "$RESTORE_ID" db_restoring >/dev/null
${COMPOSE[@]+"${COMPOSE[@]}"} stop "$APP_SERVICE" >/dev/null
backend_stopped=1
destructive=1
say "Replacing the database."
restore_db_replace
reprovision_grants || die "Restored database grants could not be reprovisioned."

control rehydrate "$RESTORE_ID" --archive-id "$archive_id" --kind "$kind" \
  --requested-by "$requested_by" \
  --control-record "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/restore-control.json" \
  --manifest "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/bundle/manifest.json" >/dev/null
control restore-objects "$RESTORE_ID" --bundle-root "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/bundle" \
  --manifest "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/bundle/manifest.json" \
  --journal "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/swap-journal.jsonl" >/dev/null
control stage "$RESTORE_ID" validating >/dev/null
control validate "$RESTORE_ID" >/dev/null
if [[ "$(deployment_value SPACEWORKS_REDIS)" != none ]]; then
  control purge-broker "$RESTORE_ID" >/dev/null
fi

if [[ "$kind" == "disaster" || "$decision" == "reset" ]]; then
  control quarantine "$RESTORE_ID" --reason \
    "Disaster/cross-server restore or operator-selected authority reset." >/dev/null
  quarantined=1
  say "Restore completed in quarantine. Nobody can sign in yet. Run: bash scripts/recover-superadmin.sh <username>, sign in at /admin with the password it prints and press Lift quarantine, before starting: ${WORKER_SERVICES[*]}."
else
  control complete "$RESTORE_ID" >/dev/null
  say "In-place rollback completed without authority reset after the reviewed diff."
fi
restore_work remove destructive-started
finished=1
control cleanup-rollback "$RESTORE_ID" >/dev/null
cleanup_completed_restore_plaintext || die 'Completed restore plaintext cleanup failed; private work was retained.'
restart_backend
restart_workers
say "Restore supervisor completed."
