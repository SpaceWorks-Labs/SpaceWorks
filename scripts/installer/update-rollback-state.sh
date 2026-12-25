#!/usr/bin/env bash
# Capture with the pinned image and prove the database name/OID/UUID as its owner.
rollback_state_run() {
  local action="$1" database="$2" database_oid="$3" database_uuid="$4" input="${5:-}"
  local tools="${ROLLBACK_TOOLS:-$UPDATE_SCRIPT_DIR/installer}" mounts=() url='' mode=direct user='' password=''
  local no_pathconv="${MSYS_NO_PATHCONV:-}"
  if [[ "$(deployment_value SPACEWORKS_DATABASE)" == external ]]; then
    url="$(deployment_value SPACEWORKS_MAINTENANCE_DATABASE_URL)"
    mode="$(deployment_value DATABASE_MAINTENANCE_CONNECTION_MODE)"
    [[ -n "$url" && "${mode:-direct}" =~ ^(direct|session)$ ]] || return 1
  else
    user="$(deployment_value POSTGRES_USER)"
    password="$(deployment_value POSTGRES_PASSWORD)"
    [[ -n "$password" ]] || return 1
  fi
  if command -v cygpath >/dev/null 2>&1; then
    tools="$(cygpath -m "$tools")" || return
    [[ -z "$input" ]] || input="$(cygpath -m "$input")" || return
    no_pathconv=1
  fi
  if [[ "$action" == backup ]]; then
    mounts=(-v "$input:/rollback-backup")
  elif [[ -n "$input" ]]; then
    mounts=(-v "$input:/rollback-input.json:ro")
  fi
  SW_ROLLBACK_OWNER_URL="$url" SW_ROLLBACK_OWNER_USER="${user:-makerspace}" SW_ROLLBACK_OWNER_PASSWORD="$password" \
    DATABASE_CONNECTION_MODE="${mode:-direct}" MSYS_NO_PATHCONV="$no_pathconv" \
    "${COMPOSE[@]}" run --rm --no-deps -T --user 0:0 --entrypoint python \
    -e SW_ROLLBACK_OWNER_URL -e SW_ROLLBACK_OWNER_USER -e SW_ROLLBACK_OWNER_PASSWORD -e DATABASE_CONNECTION_MODE \
    -v "$tools:/rollback-state:ro" "${mounts[@]}" "$APP_SERVICE" \
    /rollback-state/rollback-state.py "$action" "$database" "$database_oid" "$database_uuid" "$backup_name"
}

create_rollback_snapshot() {
  local temporary dump target="$ROOT/backups/$backup_name"
  [[ ! -e "$target" && ! -L "$target" && ! -e "$target.state.json" && ! -L "$target.state.json" ]] || return 1
  temporary="$(mktemp "$ROOT/backups/.rollback-state.XXXXXX")" || return
  dump="$(mktemp "$ROOT/backups/.rollback-backup.XXXXXX")" || { rm -f -- "$temporary"; return 1; }
  if ! rollback_state_run backup "$@" "$dump" > "$temporary" || [[ ! -s "$temporary" || ! -s "$dump" ]] \
    || ! mv -fT -- "$temporary" "$target.state.json" || ! mv -fT -- "$dump" "$target"; then
    rm -f -- "$temporary" "$dump"
    return 1
  fi
}

post_update_activity() {
  printf '%s\n' 'rollback_post_update_activity: Post-update activity exists. Roll forward with a fixed release instead.' >&2
  return 65
}

check_rollback_activity() {
  case "$proof" in
    dirty) post_update_activity ;;
    checkpoint) rollback_state_run compare "$name" "$oid" "$uuid" "$ROOT/.spaceworks-rollback.json" ;;
    *) printf '%s\n' 'rollback_state_unverified: No verified migration checkpoint.' >&2; return 1 ;;
  esac
}

check_update_backup_before_migration() {
  # Old writers can commit between the dump and the stop. Such an update can
  # proceed, but will never get a checkpoint that would hide those writes.
  UPDATE_ROLLBACK_ACTIVITY=0
  rollback_state_run compare-backup "$@" "$ROOT/backups/$backup_name.state.json" || UPDATE_ROLLBACK_ACTIVITY=1
}

checkpoint_migrated_release() {
  local rollback_image="$MAKERSPACE_BACKEND_IMAGE:$version" temporary status=0
  if [[ "$UPDATE_ROLLBACK_ACTIVITY" == 0 ]]; then
    temporary="$(mktemp "$ROOT/backups/.rollback-checkpoint.XXXXXX")" || return
    rollback_state_run arm "$@" > "$temporary" || status=$?
    if [[ "$status" == 0 ]]; then
      rollback_record checkpoint < "$temporary" || status=$?
      rm -f -- "$temporary"
      return "$status"
    fi
    rm -f -- "$temporary"
  fi
  rollback_record activity || return
  warn 'Rollback is unavailable for this update. Roll forward with a fixed release if needed.'
}

# An update that is killed after it began to change server files leaves this one-line journal, and the next
# run goes on from there. It names the step, the releases and the private copies; never a setting.
#   files                 server files or settings may be changed; the old app was not touched
#   stopped               the new files are complete and the writers are stopped
#   migrating-0 or -1     migrations may have run (1: somebody wrote after the backup)
#   reverted              the update failed and the old app runs again, with the new files around it
#   restoring             the old files are being put back after that
write_update_journal() {
  local temporary journal="$ROOT/.spaceworks-update-pending"
  # What the step relies on must be on the disk before the journal names it.
  sync -f -- "$ROOT" "$ROOT/backups" 2>/dev/null || sync
  temporary="$(mktemp "$ROOT/.deploy-journal.XXXXXX")" || return
  printf '1 %s %s %s %s %s %s\n' "$1" "${previous_version:--}" "$version" "$backup_name" "${HOST_CONFIG_BACKUP_DIR##*/}" \
    "$SPACEWORKS_PRIVILEGED_TARGET_NAME|$SPACEWORKS_PRIVILEGED_TARGET_OID|$SPACEWORKS_PRIVILEGED_TARGET_UUID" > "$temporary" \
    && env_file_flush "$temporary" && mv -fT -- "$temporary" "$journal" && { sync -f -- "$ROOT" 2>/dev/null || sync; }
}

clear_update_journal() { rm -f -- "$ROOT/.spaceworks-update-pending"; }

read_update_journal() {
  local journal="$ROOT/.spaceworks-update-pending" line='' release='[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}'
  local identity='([A-Za-z_][A-Za-z0-9_$]{0,62})\|([1-9][0-9]*)\|([0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12})'
  [[ ! -f "$journal" || -L "$journal" ]] || read -r line < "$journal" || true
  [[ "$line" =~ ^1\ (files|stopped|migrating-[01]|reverted|restoring)\ (-|$release)\ ($release)\ (pre-update-[0-9TZ]+-[0-9]+\.(sql\.gz|dump))\ (host-config-[0-9TZ]+-[0-9]+)\ $identity$ ]] \
    && [[ -f "$ROOT/backups/${BASH_REMATCH[6]}/files" && ! -L "$ROOT/backups" && ! -L "$ROOT/backups/${BASH_REMATCH[6]}" ]] \
    || die 'The record of the interrupted update is damaged. Nothing was changed. See docs/update-recovery.md.'
  UPDATE_STEP="${BASH_REMATCH[1]}"
  previous_version="${BASH_REMATCH[2]#-}"
  version="${BASH_REMATCH[3]}"
  backup_name="${BASH_REMATCH[4]}"
  HOST_CONFIG_BACKUP_DIR="$ROOT/backups/${BASH_REMATCH[6]}"
  export SPACEWORKS_PRIVILEGED_TARGET_NAME="${BASH_REMATCH[7]}" SPACEWORKS_PRIVILEGED_TARGET_OID="${BASH_REMATCH[8]}" \
    SPACEWORKS_PRIVILEGED_TARGET_UUID="${BASH_REMATCH[9]}" SPACEWORKS_PRIVILEGED_TARGET_REQUIRED=1
}

# The caller holds both locks and has used no Compose command yet: the record of the files may be out of step.
resume_interrupted_update() {
  [[ -e "$ROOT/.spaceworks-update-pending" || -L "$ROOT/.spaceworks-update-pending" ]] || return 0
  read_update_journal
  if [[ "$(tr -d '[:space:]' < "$VERSION_FILE" 2>/dev/null)" == "$version" ]]; then
    clear_update_journal  # it was killed after the last step
  elif [[ "$MODULE_ONLY" == 1 ]]; then
    [[ "$UPDATE_STEP" == reverted ]] || die "The update to $version did not finish. Run the update again first."
  elif [[ "$UPDATE_STEP" == stopped || "$UPDATE_STEP" == migrating-* ]]; then
    continue_interrupted_update
    return
  else
    restore_previous_host_files
  fi
  unset version backup_name HOST_CONFIG_BACKUP_DIR "${!SPACEWORKS_PRIVILEGED_TARGET_@}"
  previous_version=''
}

# The settings stay as they are now: keys that were added since then, or a correction by hand, must not be lost.
restore_previous_host_files() {
  local sealed=("$HOST_CONFIG_BACKUP_DIR")
  if [[ "$UPDATE_STEP" == reverted ]]; then
    require_applied_settings
    write_update_journal restoring
  elif [[ "$UPDATE_STEP" == files ]]; then
    sealed+=("$ROOT/backups/$backup_name" "$ROOT/backups/$backup_name.state.json")
  fi
  say "The last update to $version did not finish. Putting back the server files from before it; the settings stay as they are."
  source "$UPDATE_SCRIPT_DIR/installer/bundle-transaction.sh"
  HOST_CONFIG_SNAPSHOT_READY=1
  rollback_host_configuration keep-settings && record_previous_release \
    || die 'The previous server files could not be put back. Run the same command again; the database was not changed.'
  source "$UPDATE_SCRIPT_DIR/installer/retention.sh"
  seal_recovery_batch "$UPDATE_SCRIPT_DIR" "$ROOT" rolled_back "${sealed[@]}" \
    || warn 'The copies of the interrupted update are kept and do not expire by themselves.'
  clear_update_journal
  [[ "$UPDATE_SCRIPT_DIR" == "$ROOT/scripts" ]] || return 0
  # This program was one of those files: start the one that is there now.
  release_update_lock
  { exec 8>&-; } 2>/dev/null || true
  trap - EXIT
  exec bash "$UPDATE_SCRIPT_DIR/update.sh" "${UPDATE_ARGUMENTS[@]}"
}

# The restored scripts make the record and the start-up proof that match them, in a shell of their own.
record_previous_release() (
  export OPS_HOST_DIR="$OPS_DIR" HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:${previous_version:-$version}"
  source "$ROOT/scripts/setup-host-orchestration.sh" && refresh_compose_config && install_producer_capability
)

# Go forward without a running app, with the recorded release, backup and first copy of the old files.
continue_interrupted_update() {
  say "The update to $version was interrupted after the app was stopped. Finishing it now."
  [[ -z "$REQUESTED_VERSION" || "$REQUESTED_VERSION" == "$version" ]] \
    || say "Afterwards run the same command again to go on to $REQUESTED_VERSION."
  UPDATE_ARGUMENTS=(--version "$version" --no-module-changes)
  REQUESTED_VERSION="$version" MODULE_REQUESTED=0
  handoff_release_bundle
  export MAKERSPACE_IMAGE_TAG="$version"
  HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$version" OPS_HOST_DIR="$OPS_DIR"
  COMPOSE=("$UPDATE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
  source "$UPDATE_SCRIPT_DIR/setup-host-orchestration.sh"
  refresh_compose_config
  [[ "$(deployment_value SPACEWORKS_DATABASE)" == external ]] || "${COMPOSE[@]}" up -d --wait db
  if [[ "$UPDATE_STEP" == migrating-* ]]; then
    UPDATE_ROLLBACK_ACTIVITY="${UPDATE_STEP#migrating-}"
    ! writers_started_since_journal || UPDATE_ROLLBACK_ACTIVITY=1
  fi
  UPDATE_RESUME=1
}

# Somebody may have started the app by hand in between; what it wrote is in no backup. Doubt counts as yes.
writers_started_since_journal() {
  local since containers container started
  since="$(stat -c %Y -- "$ROOT/.spaceworks-update-pending")" \
    && containers="$("${COMPOSE[@]}" ps -a -q "$APP_SERVICE" "${WORKER_SERVICES[@]}")" || return 0
  for container in $containers; do
    started="$(docker inspect --format '{{.State.StartedAt}}' "$container")" \
      && started="$(date -d "$started" +%s)" && ((started < since)) || return 0
  done
  return 1
}

# The writers are stopped. Compare the backup with the database once, before the first migration.
begin_update_migration() {
  if [[ "$UPDATE_STEP" != migrating-* ]]; then
    check_update_backup_before_migration "$@"
    write_update_journal "migrating-$UPDATE_ROLLBACK_ACTIVITY" || die 'Could not record the progress of the update.'
  fi
}

record_update_checkpoint() {
  local rollback_image="$MAKERSPACE_BACKEND_IMAGE:$version"
  [[ -n "$previous_version" ]] || return 0
  # An interrupted run may have recorded it already.
  if [[ "$UPDATE_RESUME" == 1 ]] && rollback_record verify >/dev/null 2>&1; then return 0; fi
  checkpoint_migrated_release "$@" || die 'Could not record the migration checkpoint.'
}
