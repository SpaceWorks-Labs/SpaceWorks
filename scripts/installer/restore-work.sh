#!/usr/bin/env bash
# Refuse redirected work paths before root writes or removes plaintext.
validate_restore_workspace() {
  local path
  [[ "$OPS_WORK_DIR" == "$OPS_DIR/work" && "$WORK" == "$OPS_WORK_DIR/restore-$RESTORE_ID" \
     && "$BUNDLE" == "$WORK/bundle" ]] || return 1
  for path in "$OPS_WORK_DIR" "$WORK" "$BUNDLE"; do
    [[ ! -L "$path" && ( ! -e "$path" || -d "$path" ) ]] || return 1
  done
  for path in "$ARCHIVE" "$PLAIN" "$JOURNAL" "$PRE_DB" "$CONTROL_RECORD" "$DESTRUCTIVE_MARKER"; do
    [[ ! -L "$path" && ( ! -e "$path" || -f "$path" ) ]] || return 1
  done
}

# Root never writes inside $WORK: uid 10001 owns it (from the start on a resumed
# restore), so any entry there may be a planted symlink. The runtime user writes stdin
# to the named file at its container path; a redirect can only reach its own files.
write_restore_work_file() {
  ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T backend --role management sh -c \
    'umask 077 && cat > "$1"' sh "/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/$1"
}

# Remove entries of this restore's workspace through the non-following walk (host-paths.sh).
restore_work() {
  local action="$1"; shift
  work_path "$action" "${@/#/restore-$RESTORE_ID/}"
}

# A key inside ops/work sits in uid 10001's directory: root never opens it, and age reads it
# at its container path. Only an operator key elsewhere is streamed in by the runtime user.
stage_restore_identity() {
  if [[ "$IDENTITY_FILE" == "$OPS_WORK_DIR/"* ]]; then
    RESTORE_IDENTITY="/var/lib/spaceworks/ops/work/${IDENTITY_FILE#"$OPS_WORK_DIR/"}"
  else
    write_restore_work_file identity < "$IDENTITY_FILE"
    RESTORE_IDENTITY="/var/lib/spaceworks/ops/work/restore-$RESTORE_ID/identity"
  fi
}

cleanup_completed_restore_plaintext() {
  [[ "$finished" == 1 ]] || return 1
  validate_restore_workspace || return
  prove_terminal_restore || return
  # Completed DB/object validation and cleanup-rollback have already succeeded.
  # Ambiguous/failed operations retain their private rollback material.
  # pre-restore.dump sat in the workspace in older releases; now it is in the root-only directory.
  restore_work remove archive.tar pre-restore.dump restore-control.json || return
  remove_restore_private || return
  restore_work remove-tree bundle || return
  seal_terminal_restore_work restored
}

seal_terminal_restore_work() {
  local outcome="$1"
  validate_restore_workspace || return
  prove_terminal_restore || return
  source "$RESTORE_SCRIPT_DIR/installer/retention.sh"
  # Keep receipts above app-writable work/: the runtime UID cannot forge terminal
  # permission to age-delete a root supervisor's pre-restore database snapshot.
  local batch=("$WORK")
  [[ ! -d "$RESTORE_PRIVATE" ]] || batch+=("$RESTORE_PRIVATE")
  seal_recovery_batch "$RESTORE_SCRIPT_DIR" "$OPS_DIR" "$outcome" "${batch[@]}" || return
  expire_recovery_batches "$RESTORE_SCRIPT_DIR" "$OPS_DIR" "${batch[@]}"
}

prove_terminal_restore() {
  "${COMPOSE[@]}" run --rm --no-deps -T backend --role management python -c \
    "$(cat "$RESTORE_SCRIPT_DIR/installer/restore-terminal.py")" "$RESTORE_ID" >/dev/null
}

retain_rolled_back_restore() {
  control cleanup-rollback "$RESTORE_ID" >/dev/null || return
  prove_terminal_restore || return
  restore_work remove destructive-started || return
  seal_terminal_restore_work rolled_back
}

reconcile_completed_restore_work() {
  control cleanup-rollback "$RESTORE_ID" >/dev/null || return
  prove_terminal_restore || return
  restore_work remove destructive-started || return
  finished=1
  cleanup_completed_restore_plaintext
}
