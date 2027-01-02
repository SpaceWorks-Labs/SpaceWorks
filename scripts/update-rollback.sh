#!/usr/bin/env bash
# What a failed update does once the app is stopped. Old code never starts on a changed database: with no
# migration run, the old release comes back by itself; otherwise the app stays closed and the update goes
# forward. The explicit --rollback path restores the database before it starts old images.

# Asked with the new release while the old one still serves: would a migration refuse the data that is there?
# Status 3 is the check's own "these rows would be refused"; anything else means it did not get that far.
check_data_before_update() {
  local status=0
  "${COMPOSE[@]}" run --rm --no-deps -T migrate --role migrate python manage.py preflight_upgrade || status=$?
  [[ "$status" != 0 ]] || return 0
  say_how_to_continue
  [[ "$status" != 3 ]] || die "The check of the existing data did not pass; see above. ${previous_version:-The old release} keeps running and nothing was migrated. Change those entries in the app first."
  die "The check of the existing data could not run (status $status); see the error above. It says nothing about your data. ${previous_version:-The old release} keeps running and nothing was migrated. Check that the database runs and the disk has free space, then run the command above."
}

# The applied migrations as the database owner reads them: "how many|last one".
applied_migrations() {
  local mark
  mark="$(rollback_state_run migrations "$SPACEWORKS_PRIVILEGED_TARGET_NAME" "$SPACEWORKS_PRIVILEGED_TARGET_OID" \
    "$SPACEWORKS_PRIVILEGED_TARGET_UUID")" || return
  mark="${mark//$'\r'/}"
  [[ "$mark" =~ ^[0-9]+\|[0-9]+$ ]] || return 1
  printf '%s\n' "$mark"
}

# Kept before the app is stopped. A continued update compares with the same record.
record_applied_migrations() { applied_migrations > "$ROOT/.spaceworks-update-migrations"; }

# Doubt counts as "a migration ran".
no_migration_ran() {
  local before now
  before="$(cat "$ROOT/.spaceworks-update-migrations" 2>/dev/null)" && now="$(applied_migrations)" \
    && [[ -n "$before" && "$before" == "$now" ]]
}

# Put the old server files back, then start the old release from them.
restore_old_release() {
  UPDATE_STEP=reverted
  write_update_journal reverted || return
  restore_previous_host_files stay
  export MAKERSPACE_IMAGE_TAG="$previous_version"
  COMPOSE=("$ROOT/scripts/spaceworks-compose.sh" bundled)
  # --no-deps: no migration job of either release runs.
  start_update_runtime && refresh_update_proxy_edges && wait_for_backend \
    && printf '%s\n' "$previous_version" > "$VERSION_FILE"
}

# The one command for every state. It runs the NEW updater, as the installer starts it: the updater in the
# install folder can be the old one again.
continue_command() {
  local sudo=''
  [[ "$EUID" != 0 || -z "${SUDO_USER:-}" ]] || sudo='sudo env '
  printf 'curl -fsSL https://github.com/%s/releases/latest/download/install.sh | %sSPACEWORKS_VERSION=%s SPACEWORKS_DIR=%q SPACEWORKS_REPOSITORY=%s sh -s -- --non-interactive' \
    "$SPACEWORKS_REPOSITORY" "$sudo" "$version" "$ROOT" "$SPACEWORKS_REPOSITORY"
}

say_how_to_continue() {
  say 'Correct the cause shown above, then continue the update with this one command:'
  printf '  %s\n' "$(continue_command)"
}

# A failed start can leave the app stopped with nothing to finish. The update needs it running.
start_installed_release() {
  local installed
  check_container_names
  installed="$(tr -d '[:space:]' < "$VERSION_FILE" 2>/dev/null)"
  [[ -n "$installed" ]] && ! "${COMPOSE[@]}" exec -T "$APP_SERVICE" true >/dev/null 2>&1 || return 0
  say "The app is not running; starting release $installed first."
  MAKERSPACE_IMAGE_TAG="$installed" "${COMPOSE[@]}" up -d && MAKERSPACE_IMAGE_TAG="$installed" wait_for_backend && return 0
  version="${REQUESTED_VERSION:-$installed}"
  say_how_to_continue
  die "Release $installed did not start; see above. Nothing was changed."
}

# A run that stops before it changes anything leaves a backup that no update owns: let it expire.
expire_unused_backup() {
  [[ "${backup_name:-}" == pre-update-* && "$UPDATE_RESUME" == 0 && "${RELEASE_ROLLBACK:-0}" == 0 \
    && ! -e "$ROOT/.spaceworks-update-pending" ]] || return 0
  seal_update_backups rolled_back >/dev/null 2>&1 || true
}

rollback_application_images() {
  UPDATE_ROLLBACK_PROVEN=0
  if ! "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" migrate; then
    warn 'Could not stop the application. Check the containers before attempting recovery.'
    return 1
  fi
  if [[ ! "$previous_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]]; then
    say "The update failed and the previous release is unknown. The pre-update backup is at backups/$backup_name."
    say 'Application writers are stopped.'
    say 'Run bash scripts/update.sh --rollback to check whether the backup can be restored.'
    return 1
  fi
  if ! no_migration_ran; then
    say "The update to $version failed after the database may have been changed, so $previous_version was not started on it."
    say "The site stays closed. The backup is backups/$backup_name."
    say_how_to_continue
    return 1
  fi
  say "Update failed; rolling application containers back to $previous_version."
  say "The database was not changed."
  if (restore_old_release); then
    UPDATE_ROLLBACK_PROVEN=1
    say "Rollback complete: $previous_version is healthy."
    cleanup_run_once_jobs || warn "Could not remove finished rollback jobs."
    say "The pre-update backup is kept at backups/$backup_name."
  else
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || true
    say "ERROR: $previous_version could not be started again. The site stays closed."
    say_how_to_continue
    return 1
  fi
}
