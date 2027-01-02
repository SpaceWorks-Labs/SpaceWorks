#!/usr/bin/env bash
# Go on with an update that was killed half-way. Sourced by update.sh.

# An update that is killed after it began to change server files leaves this one-line journal, and the next
# run goes on from there. It names the step, the releases and the private copies; never a setting.
#   files                 server files or settings may be changed; the old app was not touched
#   stopped               the new files are complete and the writers are stopped
#   migrating-0 or -1     migrations may have run (1: somebody wrote after the backup)
#   reverted              the update failed before any migration; the old files are about to come back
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

clear_update_journal() { rm -f -- "$ROOT/.spaceworks-update-pending" "$ROOT/.spaceworks-update-migrations"; }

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
    # It was killed after the last step: its private copies were not marked as finished yet.
    seal_update_backups updated || warn 'The copies of the finished update are kept and do not expire by themselves.'
    clear_update_journal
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

# What an update itself may do to the settings: give the renamed organisation its name, save the repository,
# drop the release tag and the retired "updates" tombstone, and add what is missing. SETTINGS is the file
# from before it.
update_wrote_setting() {
  local name="$1" before="$2" value expected names
  case "$name" in
    SPACEWORKS_REPOSITORY|MAKERSPACE_BACKEND_IMAGE|MAKERSPACE_FRONTEND_IMAGE)
      value="$(env_file_value "$name" "$before")" || return 1
      expected="$(renamed_release_value "$name" "$value")"
      expected="${expected:-$value}"
      [[ -n "$expected" || "$name" != SPACEWORKS_REPOSITORY ]] || expected=SpaceWorks-Labs/SpaceWorks
      env_file_has "$name" "$ROOT/.env" && [[ "$(env_file_value "$name" "$ROOT/.env")" == "$expected" ]]
      return ;;
    TOMBSTONED_APPS)
      source "$UPDATE_SCRIPT_DIR/retire-update-tombstone.sh"
      value="$(env_file_value "$name" "$before")" && env_file_has "$name" "$ROOT/.env" \
        && [[ "$(env_file_value "$name" "$ROOT/.env")" == "$(without_update_tombstone "$value")" ]]
      return ;;
    MAKERSPACE_IMAGE_TAG) [[ -z "$(env_file_value "$name" "$ROOT/.env")" ]]; return ;;
  esac
  value="$(env_file_value "$name" "$before" 2>/dev/null)" && [[ -z "$value" ]] || return 1
  case "$name" in
    SPACEWORKS_OPS_HOST_DIR|SPACEWORKS_HOST_STATE_DIR|EVENT_STATION_PIN_PEPPER|PII_MASTER_KEY|PII_SEARCH_HASH_KEY) return 0 ;;
    PUSH_TOKEN_HMAC_KEY|ACCOUNT_PII_MASTER_KEY|MESSAGING_RECIPIENT_HASH_KEY|PLATFORM_STAFF_ORIGINS) return 0 ;;
    EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY|EVENT_REGISTRATION_CREDENTIAL_KEYS|EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION) return 0 ;;
    TENANT_MIGRATION_AGE_RECIPIENT|TENANT_MIGRATION_AGE_IDENTITY_FILE) return 0 ;;
  esac
  # A setting given on the command line is saved too; the same command gives it again.
  source "$UPDATE_SCRIPT_DIR/installer/environment-continuity.sh"
  names="$(installer_environment_names)"
  [[ $'\n'"$names"$'\n' == *$'\n'"$name"$'\n'* && -v "$name" ]] \
    && [[ "$(env_file_value "$name" "$ROOT/.env" 2>/dev/null)" == "${!name}" ]]
}

# CHANGED names settings and files, never a value. Somebody else's change needs a yes.
accept_foreign_changes() {
  local answer=''
  (($# > 0)) || return 0
  warn "This was changed after the update stopped, and not by the update: $*"
  if [[ "${SPACEWORKS_ACCEPT_CHANGES:-}" != 1 ]]; then
    if [[ -t 0 && -t 2 ]]; then
      printf 'Finish the update with these changes? [y/N]: ' >&2
      IFS= read -r answer || answer=''
    fi
    [[ "$answer" =~ ^([Yy]|[Yy][Ee][Ss])$ ]] \
      || die 'The update did not go on. Undo these changes and run the same command again, or keep them: write SPACEWORKS_ACCEPT_CHANGES=1 right before the word sh or bash in that command.'
  fi
  say 'Going on with these changes.'
}

# What the update is about to write, so that a later run can tell it from a change by hand.
record_incoming_files() (
  cd "$1" && host_bundle_files && sha256sum -- "${HOST_BUNDLE_FILES[@]}" > "$HOST_CONFIG_BACKUP_DIR/incoming.sha256"
)

# Server files that hold neither what was there before the update nor what it was writing.
changed_server_files() {
  local state file hash name
  local -A incoming=()
  if [[ -f "$HOST_CONFIG_BACKUP_DIR/incoming.sha256" ]]; then
    while read -r hash name; do incoming["${name#\*}"]="$hash"; done < "$HOST_CONFIG_BACKUP_DIR/incoming.sha256"
  fi
  while read -r state file; do
    case "$file" in .env|.spaceworks-*) continue ;; esac
    if [[ -f "$ROOT/$file" ]]; then
      [[ "$state" != present ]] || ! cmp -s -- "$HOST_CONFIG_BACKUP_DIR/$file" "$ROOT/$file" || continue
      hash="$(sha256sum < "$ROOT/$file")"
      [[ "${hash%% *}" != "${incoming[$file]:-}" ]] || continue
    else
      # The update itself only removes files that the new release no longer has.
      [[ "$state" != absent && -n "${incoming[$file]:-}" ]] || continue
    fi
    printf '%s\n' "$file"
  done < "$HOST_CONFIG_BACKUP_DIR/files"
}

# Set REPLACED to those files and say what is about to happen to them.
name_replaced_files() {
  local file list
  REPLACED=()
  list="$(changed_server_files)" || die 'Could not compare the server files.'
  while IFS= read -r file; do
    [[ -z "$file" ]] || REPLACED+=("$file")
  done <<< "$list"
  ((${#REPLACED[@]} == 0)) \
    || warn "The server files from before the update will replace these, so copy your change elsewhere first: ${REPLACED[*]}"
}

# Before the old server files come back: name what was changed by hand, in the settings and in the files.
check_settings_since_update() {
  local before="$HOST_CONFIG_BACKUP_DIR/.env" name changed=()
  if [[ "$UPDATE_STEP" != files ]]; then before="$HOST_CONFIG_BACKUP_DIR/applied.env"; fi
  while IFS= read -r name; do
    [[ -z "$name" ]] || { [[ "$UPDATE_STEP" == files ]] && update_wrote_setting "$name" "$before"; } || changed+=("$name")
  done <<< "$(env_file_changed_names "$before" "$ROOT/.env")"
  if [[ -f "$HOST_CONFIG_BACKUP_DIR/.spaceworks-layer" ]]; then
    cmp -s -- "$HOST_CONFIG_BACKUP_DIR/.spaceworks-layer" "$ROOT/.spaceworks-layer" || changed+=(.spaceworks-layer)
  fi
  name_replaced_files
  changed+=(${REPLACED[@]+"${REPLACED[@]}"})
  accept_foreign_changes ${changed[@]+"${changed[@]}"}
}

# After the app was stopped the record describes exactly what the update wrote, so the normal check applies.
check_record_since_update() {
  local stage file changed=()
  ! settings_are_applied || return 0
  stage="$(cd "$UPDATE_SCRIPT_DIR/.." && pwd)"
  while IFS= read -r file; do
    [[ -z "$file" ]] || changed+=("$file")
  done <<< "$(env_file_changed_names "$HOST_CONFIG_BACKUP_DIR/applied.env" "$ROOT/.env")"
  ((${#changed[@]})) || cmp -s -- "$HOST_CONFIG_BACKUP_DIR/applied.env" "$ROOT/.env" || changed+=(.env)
  host_bundle_files
  for file in "${HOST_BUNDLE_FILES[@]}"; do
    [[ "$file" == *.yml ]] || continue
    cmp -s -- "$stage/$file" "$ROOT/$file" || changed+=("$file")
  done
  accept_foreign_changes "${changed[@]:-the record of the settings}"
  refresh_compose_config
}

# A copy of the settings as the update left them, beside the first copy of the old files.
keep_applied_settings() {
  # An equal copy stays as it is: the rollback record holds a fingerprint of this folder.
  ! cmp -s -- "$ROOT/.env" "$HOST_CONFIG_BACKUP_DIR/applied.env" || return 0
  (umask 077; cp -- "$ROOT/.env" "$HOST_CONFIG_BACKUP_DIR/applied.env.new") \
    && mv -fT -- "$HOST_CONFIG_BACKUP_DIR/applied.env.new" "$HOST_CONFIG_BACKUP_DIR/applied.env" \
    || die 'Could not keep a copy of the settings.'
}

# The settings stay as they are now: keys that were added since then, or a correction by hand, must not be lost.
restore_previous_host_files() {
  local sealed=("$HOST_CONFIG_BACKUP_DIR")
  if [[ "$UPDATE_STEP" == reverted ]]; then
    require_applied_settings
    # The record covers the settings and Compose files only, not the scripts that are replaced next.
    name_replaced_files
    accept_foreign_changes ${REPLACED[@]+"${REPLACED[@]}"}
    keep_applied_settings
    write_update_journal restoring
  else
    check_settings_since_update
  fi
  if [[ "$UPDATE_STEP" == files ]]; then
    sealed+=("$ROOT/backups/$backup_name" "$ROOT/backups/$backup_name.state.json")
  fi
  say "The last update to $version did not finish. Putting back the server files from before it; the settings stay as they are."
  source "$UPDATE_SCRIPT_DIR/installer/bundle-transaction.sh"
  # Read before the restore: run from the install folder, it removes files that the old release did not have.
  source "$UPDATE_SCRIPT_DIR/installer/retention.sh"
  HOST_CONFIG_SNAPSHOT_READY=1
  rollback_host_configuration keep-settings && record_previous_release \
    || die 'The previous server files could not be put back. Run the same command again; the database was not changed.'
  seal_recovery_batch "$UPDATE_SCRIPT_DIR" "$ROOT" rolled_back "${sealed[@]}" \
    || warn 'The copies of the interrupted update are kept and do not expire by themselves.'
  clear_update_journal
  [[ "${1:-}" != stay && "$UPDATE_SCRIPT_DIR" -ef "$ROOT/scripts" ]] || return 0
  if [[ "$previous_version" == 0.9.* ]]; then  # the 0.9.x updater would update with its own old files
    say_how_to_continue
    die 'The server files from before the update are back. Do not use the updater among them.'
  fi
  # This program was one of those files: start the one that is there now.
  release_update_lock
  { exec 8>&-; } 2>/dev/null || true
  trap - EXIT
  pass_given_keys
  exec bash "$UPDATE_SCRIPT_DIR/update.sh" "${UPDATE_ARGUMENTS[@]}"
}

# The restored scripts make the record and the start-up proof that match them, in a shell of their own.
record_previous_release() (
  export OPS_HOST_DIR="$OPS_DIR" HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:${previous_version:-$version}"
  source "$ROOT/scripts/setup-host-orchestration.sh" && refresh_compose_config && install_producer_capability
)

# Go forward without a running app, with the recorded release, backup and first copy of the old files.
continue_interrupted_update() {
  check_only_stored_keys "$ROOT/.env"  # the interrupted run has saved every key that it was given
  check_container_names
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
  check_record_since_update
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
