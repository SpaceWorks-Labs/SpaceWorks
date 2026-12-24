#!/usr/bin/env bash
# Called only with operation.lock held and the signed preflight already accepted.
# $ROOT belongs to the install's own, less trusted account. Root therefore keeps every temporary
# file in $IMPORT_PRIVATE (root-only) and uses names in $ROOT through root-files.py alone.
root_file() { python3 -I "$RESTORE_SCRIPT_DIR/installer/root-files.py" "$ROOT" "$@"; }

prepare_import_private() { IMPORT_PRIVATE="$(umask 077 && mktemp -d "$OPS_DIR/import-private.XXXXXX")"; }

remove_import_private() { [[ -z "${IMPORT_PRIVATE:-}" ]] || rm -rf -- "$IMPORT_PRIVATE"; }

install_continuity_environment() { root_file replace .env < "$1"; }

# Read the named backup in $ROOT completely before anything replaces the live settings.
restore_environment_backup() {
  ( umask 077; root_file read "$env_backup" > "$IMPORT_PRIVATE/rollback.env" ) || return
  install_continuity_environment "$IMPORT_PRIVATE/rollback.env"
}

install_import_environment() {
  local backend_container
  backend_container="$("${COMPOSE[@]}" ps -q backend)" || return
  HOST_CONFIG_IMAGE="$(docker inspect --format '{{.Image}}' "$backend_container")" || return
  [[ "$HOST_CONFIG_IMAGE" =~ ^sha256:[0-9a-f]{64}$ ]] || die 'Cannot pin the installed configuration tooling.'
  source "$RESTORE_SCRIPT_DIR/setup-host-orchestration.sh"
  env_backup=".env.pre-restore-$(date -u +%Y%m%dT%H%M%SZ)-$$"
  root_file create "$env_backup" < "$IMPORT_PRIVATE/current.env" || return
  # Preserve exact record bytes, owner and permissions, including every overlay.
  # The root-owned snapshot is named by its work directory alone: record-snapshot.py walks
  # /ops, work and that name without following a link (uid 10001 owns ops/work and could
  # swap any of it), then creates records.json O_EXCL|O_NOFOLLOW. Never a bind of $WORK.
  RECORDS_SHA256="$(docker run --rm --user 0:0 --network none --entrypoint python \
    -v "$OPS_DIR:/ops" "$HOST_CONFIG_IMAGE" -c \
    "$(cat "$RESTORE_SCRIPT_DIR/installer/record-snapshot.py")" snapshot /ops "${WORK##*/}")" || return
  RECORDS_SHA256="${RECORDS_SHA256//$'\r'/}"
  [[ "$RECORDS_SHA256" =~ ^[0-9a-f]{64}$ ]] || return 1
  import_env_applied=1
  python3 "$RESTORE_SCRIPT_DIR/installer/import-journal.py" begin "$ROOT" "$OPS_DIR" \
    "$WORK" "$env_backup" "$HOST_CONFIG_IMAGE" "$RECORDS_SHA256" || return
  # The root-made merge of the validated continuity keys (import-backup.sh), never a work file.
  install_continuity_environment "$CONTINUITY_ENV" || return
  refresh_compose_config || return
  deployment_services || return
  "${COMPOSE[@]}" up -d --no-deps --force-recreate "$APP_SERVICE" "${WORKER_SERVICES[@]}" || return
}

rollback_import_environment() {
  [[ "${import_env_applied:-0}" == 1 ]] || return 0
  if [[ "${import_env_ambiguous:-0}" == 1 ]]; then
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" >/dev/null 2>&1 || true
    echo 'Restore registration may have committed; environment rollback was refused. Keep writers stopped and inspect the retained restore intent and private recovery journals.' >&2
    return 1
  fi
  restore_environment_backup || return
  [[ -n "${RECORDS_SHA256:-}" ]] \
    || echo 'An older release began this import, so the saved topology is checked by its owner only.' >&2
  docker run --rm --user 0:0 --network none --entrypoint python \
    -v "$OPS_DIR:/ops" "$HOST_CONFIG_IMAGE" -c \
    "$(cat "$RESTORE_SCRIPT_DIR/installer/record-snapshot.py")" restore /ops "${WORK##*/}" \
    ${RECORDS_SHA256:+"$RECORDS_SHA256"} || return
  if ! "${COMPOSE[@]}" up -d --no-deps --force-recreate "$APP_SERVICE" "${WORKER_SERVICES[@]}"; then
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || true
    echo 'Continuity rollback could not restart writers; leave them stopped and recover from the private environment backup.' >&2
    return 1
  fi
  [[ ! -e "$ROOT/.spaceworks-import-pending.json" ]] || \
    python3 "$RESTORE_SCRIPT_DIR/installer/import-journal.py" clear "$ROOT" "$OPS_DIR" || return
  source "$RESTORE_SCRIPT_DIR/installer/retention.sh"
  seal_recovery_batch "$RESTORE_SCRIPT_DIR" "$ROOT" rolled_back "$ROOT/$env_backup" \
    || echo 'Configuration rollback succeeded; its private backup is retained without automatic expiry.' >&2
}

recover_import_environment() {
  [[ -e "$ROOT/.spaceworks-import-pending.json" ]] || return 0
  local transport
  prepare_import_private || return
  transport="$IMPORT_PRIVATE/journal"
  python3 "$RESTORE_SCRIPT_DIR/installer/import-journal.py" read "$ROOT" "$OPS_DIR" > "$transport" || {
    remove_import_private; return 1;
  }
  { IFS= read -r -d '' WORK; IFS= read -r -d '' env_backup; IFS= read -r -d '' HOST_CONFIG_IMAGE
    IFS= read -r -d '' RECORDS_SHA256; } < "$transport"
  import_env_applied=1
  rollback_import_environment || return
  import_env_applied=0
  remove_import_private
  rm -rf -- "$WORK"
}
