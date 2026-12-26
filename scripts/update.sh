#!/usr/bin/env bash
set +x
set -euo pipefail
UPDATE_ARGUMENTS=("$@")
UPDATE_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$UPDATE_SCRIPT_DIR/.." && pwd)}"
cd "$ROOT"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT"
source "$UPDATE_SCRIPT_DIR/install-owner.sh"
require_install_owner "$UPDATE_SCRIPT_DIR/update.sh" "$@"
COMPOSE=("$UPDATE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
# The old wrapper/proofs are still authoritative until backup and bundle replacement.
if [[ "$UPDATE_SCRIPT_DIR" != "$ROOT/scripts" ]]; then
  COMPOSE=("$ROOT/scripts/spaceworks-compose.sh" bundled)
fi
source "$UPDATE_SCRIPT_DIR/compose-deployment.sh"
deployment_services
LOCK_DIR="$ROOT/.spaceworks-update.lock"
VERSION_FILE="$ROOT/.spaceworks-version"
RETENTION_PENDING="$ROOT/.spaceworks-retention-pending"
source "$UPDATE_SCRIPT_DIR/spaceworks-repository.sh"
configure_release_repository
source "$UPDATE_SCRIPT_DIR/installer/host-paths.sh"
resolve_host_paths || exit $?
export SPACEWORKS_OPS_HOST_DIR="$OPS_DIR"
RELEASE_API="https://api.github.com/repos/$SPACEWORKS_REPOSITORY/releases?per_page=100"
release_healthy=0
deployment_started=0
host_configuration_started=0
previous_version=""
UPDATE_LOCK_HELD=0
UPDATE_LOCK_OVERRIDE=0
MODULE_REQUESTED=0
MODULE_ONLY=0
MODULE_MODE=interactive
MODULE_INTERACTIVE=0
MODULE_MAKERSPACE=""
MODULE_ALL_MAKERSPACES=0
MODULE_WITHOUT=""
MODULE_AREAS=""
MODULE_CONFIRM_REMOVALS=0
NO_MODULE_CHANGES=0
REQUESTED_VERSION=""
RELEASE_ROLLBACK=0
BUNDLE_STAGE="" PRE_H1_BACKUP="" UPDATE_RESUME=0 UPDATE_STEP=""
say() { printf '[Space Works updater] %s\n' "$*"; }
warn() { printf '[Space Works updater] WARNING: %s\n' "$*" >&2; }
die() { printf '[Space Works updater] ERROR: %s\n' "$*" >&2; exit 1; }
retry_after_health_check() {
  die "Release $version is healthy. $1 Retry with: $(continue_command)"
}
write_installed_version() {
  local temporary
  temporary="$(mktemp "$ROOT/.spaceworks-version.XXXXXX")" || return
  if ! printf '%s\n' "$version" > "$temporary" || ! mv -fT -- "$temporary" "$VERSION_FILE"; then
    rm -f -- "$temporary"
    return 1
  fi
}
finish_verified_release() {
  persist_verified_release "$version" || retry_after_health_check 'Could not record the verified release revision.'
  if [[ "${1:-}" == retry ]]; then
    [[ -d "$RETENTION_PENDING" && ! -L "$RETENTION_PENDING" ]] || return 0
    # A same-version retry must use the verified bundle before invoking sudo.
    handoff_release_bundle
  fi
  source "$UPDATE_SCRIPT_DIR/installer/retention-schedule.sh"
  configure_retention_maintenance install "$UPDATE_SCRIPT_DIR" \
    || retry_after_health_check 'Could not install daily retention maintenance.'
  rmdir -- "$RETENTION_PENDING" || retry_after_health_check 'Could not clear the retention retry marker.'
}
recompute_storage_once() {
  local marker="$ROOT/.spaceworks-storage-recomputed-0.12.0"
  [[ ! -e "$marker" ]] || return 0
  if { [[ "${1:-}" != retry ]] || admit_privileged_target "$UPDATE_SCRIPT_DIR"; } &&
    MAKERSPACE_IMAGE_TAG="$version" "${COMPOSE[@]}" run --rm --no-deps -T backend --role management python manage.py recompute_storage; then
    : > "$marker"
  else
    warn 'Storage recompute did not finish. Rerun the updater to retry.'
  fi
}
source "$UPDATE_SCRIPT_DIR/update-lock.sh"
source "$UPDATE_SCRIPT_DIR/module-selection.sh"
source "$UPDATE_SCRIPT_DIR/cleanup-run-once.sh"
source "$UPDATE_SCRIPT_DIR/update-rollback.sh"
source "$UPDATE_SCRIPT_DIR/install-host-bundle.sh"
source "$UPDATE_SCRIPT_DIR/update-release-bundle.sh"
source "$UPDATE_SCRIPT_DIR/update-proxy-edges.sh"
source "$UPDATE_SCRIPT_DIR/installer/update-backup.sh"
source "$UPDATE_SCRIPT_DIR/installer/update-rollback-state.sh"
source "$UPDATE_SCRIPT_DIR/installer/update-resume.sh"
source "$UPDATE_SCRIPT_DIR/installer/update-restore-release.sh"
source "$UPDATE_SCRIPT_DIR/installer/privileged-target.sh"
source "$UPDATE_SCRIPT_DIR/installer/key-backfill.sh"
source "$UPDATE_SCRIPT_DIR/installer/update-options.sh"
cleanup() {
  exit_code=$?
  trap - EXIT
  set +e
  if [[ "$deployment_started" == 1 && "$release_healthy" == 0 ]]; then
    rollback_application_images
    if [[ "${UPDATE_ROLLBACK_PROVEN:-0}" == 1 ]]; then
      HOST_CONFIG_BACKUP_DIR='' # The restore already marked the copy of the old server files.
      seal_update_backups rolled_back || warn 'Healthy image rollback retained private backups without automatic expiry.'
    fi
  fi
  if [[ "$exit_code" != 0 && "$host_configuration_started" == 1 && "$deployment_started" == 0 ]]; then
    warn "Host configuration upgrade stopped before deployment; the database was not replaced."
    if declare -F rollback_host_configuration >/dev/null && rollback_host_configuration; then
      say 'Restored the exact previous host files, environment and topology records; keep the database backup.'
      clear_update_journal
      seal_update_backups rolled_back || warn 'Configuration rollback retained backups without automatic expiry.'
    else
      warn 'Host rollback needs recovery from the private host-config snapshot; keep writers stopped.'
    fi
  fi
  [[ "$exit_code" == 0 || "$host_configuration_started" == 1 ]] || expire_unused_backup
  release_update_lock
  if [[ "$exit_code" != 0 && "${ROLLBACK_IN_PROGRESS:-0}" == 1 ]]; then
    printf 'Resume with: SPACEWORKS_UPDATE_INSTALL_DIR=%q SPACEWORKS_OPS_HOST_DIR=%q SPACEWORKS_HOST_STATE_DIR=%q bash %q --rollback\n' \
      "$ROOT" "$OPS_DIR" "$HOST_STATE_DIR" "$BUNDLE_STAGE/scripts/update.sh" >&2
  elif [[ -n "$BUNDLE_STAGE" && "$BUNDLE_STAGE" == "$ROOT"/.spaceworks-update.* ]]; then
    rm -rf -- "$BUNDLE_STAGE"
  fi
  exit "$exit_code"
}
trap cleanup EXIT
SPACEWORKS_LEGACY_LOCK_ONLY=0
if [[ ! -f "$OPS_DIR/database-pointer.env" || ! -f "$ROOT/scripts/spaceworks-compose.sh" ]]; then
  SPACEWORKS_LEGACY_LOCK_ONLY=1
fi
acquire_update_lock
if [[ "$RELEASE_ROLLBACK" == 1 ]]; then restore_previous_release; exit 0; fi
[[ ! -e "$ROOT/.spaceworks-rollback-active" && ! -L "$ROOT/.spaceworks-rollback-active" ]] \
  || die 'A release rollback is incomplete. Resume --rollback before updating or changing modules.'
# The installed release was pulled under the old organisation name on older servers.
alias_renamed_release_images "$(cat "$VERSION_FILE" 2>/dev/null)" || die 'Could not give the installed images their new name.'
source "$UPDATE_SCRIPT_DIR/installer/pre-h1.sh"
resume_interrupted_update
transition_pre_h1
[[ -n "${PRE_H1_BACKUP:-}" || "$UPDATE_RESUME" == 1 ]] || require_applied_settings
source "$UPDATE_SCRIPT_DIR/retire-update-polling.sh"
retire_update_polling
if [[ "$MODULE_REQUESTED" == 1 ]]; then
  module_targets || die "Module targeting failed; no release or module changes were made."
  if [[ "$MODULE_ALL_MAKERSPACES" == 0 ]]; then
    MODULE_MAKERSPACE="${MODULE_TARGETS[0]}"
  fi
fi
if [[ "$MODULE_ONLY" == 1 ]]; then
  change_modules || die "One or more requested module changes were not applied."
  say "Module review complete."
  exit 0
fi
if [[ -z "${PRE_H1_BACKUP:-}" && "$UPDATE_RESUME" == 0 ]]; then
  start_installed_release
  # A pinned deployment checks its exact tag, including releases beyond the list's first page.
  if [[ -n "$REQUESTED_VERSION" ]]; then
    RELEASE_API="https://api.github.com/repos/$SPACEWORKS_REPOSITORY/releases/tags/v$REQUESTED_VERSION"
  fi
  release_json="$(curl --fail --silent --show-error --location \
    --connect-timeout 10 --max-time 30 --retry 2 --retry-delay 5 \
    --header 'Accept: application/vnd.github+json' \
    --header 'User-Agent: spaceworks-self-host-updater' "$RELEASE_API")" \
    || die 'Could not read the release from GitHub. Nothing was changed; check the internet connection and run the same command again.'
  version="$(printf '%s' "$release_json" | "${COMPOSE[@]}" exec -T "$APP_SERVICE" \
    python -c "$(cat "$UPDATE_SCRIPT_DIR/select-main-release.py")" "$REQUESTED_VERSION" "$SPACEWORKS_REPOSITORY")" \
    || die "Could not validate an eligible published main release. Start the app, then retry."
  version="$(printf '%s' "$version" | tr -d '\r\n')"
  [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] \
    || die "The updater requires an immutable published main release version."
  current=""
  [[ ! -f "$VERSION_FILE" ]] || current="$(tr -d '[:space:]' < "$VERSION_FILE")"
  previous_version="$current"
  if [[ "$current" == "$version" ]]; then
    verify_running_release "$version" 12 installed || die "Could not verify the revision and readiness of installed release $version."
    if ! update_recovery_ready 2>/dev/null; then
      handoff_release_bundle
      provision_update_recovery "$(cd "$UPDATE_SCRIPT_DIR/../.." && pwd -P)" \
        || die 'Could not provision protected recovery tools for the installed release.'
    fi
    finish_verified_release retry; cleanup_run_once_jobs report-migration-repairs || true
    say "$version is already installed and verified."; recompute_storage_once retry
    if [[ "$MODULE_REQUESTED" == 1 ]]; then change_modules; fi
    exit 0
  fi
  refuse_release_downgrade
  handoff_release_bundle
  say "Updating ${current:-untracked installation} to $version."
  [[ -z "$current" ]] || say "Whole-server backups made until now restore only on release $current. Write that number down next to them."
  admit_privileged_target "$UPDATE_SCRIPT_DIR" || die 'Cannot prove the privileged migration target; no host configuration was changed.'
  create_update_backup
  export MAKERSPACE_IMAGE_TAG="$version"
  docker pull "$MAKERSPACE_BACKEND_IMAGE:$version" \
    || die "Could not download release $version. Nothing was changed: $current still runs. Check the internet connection and free disk space, then run the same command again."
  provision_update_recovery "$(cd "$UPDATE_SCRIPT_DIR/../.." && pwd -P)" \
    || die 'Could not provision protected recovery tools for the selected release.'
  plan_key_backfill
  host_configuration_started=1
  prepare_host_bundle_snapshot
  # From here to the new record below, only this program changes the files that the record covers.
  require_applied_settings
  record_incoming_files "$(cd "$UPDATE_SCRIPT_DIR/.." && pwd)" || die 'Could not record the progress of the update.'
  write_update_journal files || die 'Could not record the progress of the update.'
  source "$UPDATE_SCRIPT_DIR/retire-update-tombstone.sh"
  retire_update_tombstone
  install_staged_host_bundle "$(cd "$UPDATE_SCRIPT_DIR/.." && pwd)"
  # Keep future runner and manual runs on the same configured repository.
  if [[ -f "$ROOT/.env" ]]; then
    migrate_renamed_release_owner || die 'Could not save the new release names.'
    env_file_update "$ROOT/.env" "SPACEWORKS_REPOSITORY=$SPACEWORKS_REPOSITORY"
    chmod 600 "$ROOT/.env"
  fi
  # Persist resolved host selectors before sealing; ambient values can never redirect a later run.
  source "$UPDATE_SCRIPT_DIR/setup-write-environment.sh"
  source "$UPDATE_SCRIPT_DIR/installer/environment-continuity.sh"
  forward_installer_environment || die 'Could not preserve explicit deployment settings.'
  [[ -z "$(deployment_value MAKERSPACE_IMAGE_TAG)" ]] || persist_release_image_tag ''
  for selector in SPACEWORKS_OPS_HOST_DIR SPACEWORKS_HOST_STATE_DIR; do
    env_file_has "$selector" "$ROOT/.env" || env_setting "$selector" "${!selector}"
  done
  # Pin the newly installed wrapper and record its new compose hashes before using it.
  # The direct Docker pull above did not depend on the still-old digest records.
  HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$version"
  OPS_HOST_DIR="$OPS_DIR"
  source "$UPDATE_SCRIPT_DIR/setup-host-orchestration.sh"
  source "$UPDATE_SCRIPT_DIR/setup-question-input.sh"
  source "$UPDATE_SCRIPT_DIR/installer/setup-state.sh"
  ensure_station_pepper no-refresh
  apply_key_backfill
  backfill_absent_continuity_keys || die 'Could not add the missing encryption keys.'
  backfill_platform_staff_origin || die 'Could not add the platform sign-in origin.'
  ensure_restore_key no-refresh || die 'Could not make the restore key of this server.'
  refresh_compose_config
  COMPOSE=("$UPDATE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
  say "Pulling immutable release images."
  ${COMPOSE[@]+"${COMPOSE[@]}"} pull ${IMAGE_SERVICES[@]+"${IMAGE_SERVICES[@]}"} \
    || die "Could not download all images of release $version. $current keeps running. Check the internet connection and free disk space, then run the same command again."
  # Refresh the producer proof for the new migration tree before any new workers start.
  HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$version"
  source "$UPDATE_SCRIPT_DIR/setup-host-orchestration.sh"
  install_producer_capability
  check_data_before_update
  keep_applied_settings
  record_applied_migrations || die 'Could not read the applied database migrations. The app was not stopped.'
  save_release_rollback "$previous_version" \
    "$SPACEWORKS_PRIVILEGED_TARGET_NAME|$SPACEWORKS_PRIVILEGED_TARGET_OID|$SPACEWORKS_PRIVILEGED_TARGET_UUID"
  write_update_journal stopped || die 'Could not record the progress of the update.'
fi
if [[ -z "${PRE_H1_BACKUP:-}" ]]; then
  say "Running migrations and replacing application containers. This can take up to 45 minutes and is not stuck. Progress: bash scripts/spaceworks-compose.sh bundled logs -f migrate"
  # Always exclude every local writer before the migrate dependency can start.
  # This also covers irreversible data migrations; external writers must be fenced by the operator.
  deployment_started=1
  "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}"
  rollback_target=("$SPACEWORKS_PRIVILEGED_TARGET_NAME" "$SPACEWORKS_PRIVILEGED_TARGET_OID" "$SPACEWORKS_PRIVILEGED_TARGET_UUID")
  begin_update_migration "${rollback_target[@]}"
  prepare_update_runtime
  record_update_checkpoint "${rollback_target[@]}"
  start_update_runtime
  refresh_update_proxy_edges
  verify_running_release "$version" || die "Could not verify the revision and readiness of release $version. The backup is backups/$backup_name."
fi
source "$UPDATE_SCRIPT_DIR/installer/completion.sh"
verify_full_host_completion "$UPDATE_SCRIPT_DIR" || die 'Required full-host runtime checks failed.'
release_healthy=1
if [[ ! -e "$ROOT/.git" ]]; then
  host_bundle_files
  metadata="$(cd "$UPDATE_SCRIPT_DIR/.." && pwd)/.spaceworks-release.json"
  [[ -z "${PRE_H1_BACKUP:-}" ]] || metadata="$BUNDLE_STAGE/runtime/.spaceworks-release.json"
  project_name="$("${COMPOSE[@]}" config --format json | python3 "$UPDATE_SCRIPT_DIR/installer/project-name.py")" \
    || retry_after_health_check 'Could not read the Compose project name to register the release.'
  printf '%s\n' "${HOST_BUNDLE_FILES[@]}" | python3 "$UPDATE_SCRIPT_DIR/installer/managed-files.py" \
    "$ROOT" "$metadata" "$project_name" || retry_after_health_check 'Runtime registration failed.'
fi
[[ ! -L "$RETENTION_PENDING" ]] && { [[ -d "$RETENTION_PENDING" ]] || (umask 077; mkdir -- "$RETENTION_PENDING"); } \
  || retry_after_health_check 'Could not mark retention maintenance as pending.'
write_installed_version || retry_after_health_check 'Could not write the installed release version.'
retained_paths=("$ROOT/backups/$backup_name" "$ROOT/backups/$backup_name.state.json")
[[ -z "${HOST_CONFIG_BACKUP_DIR:-}" ]] || retained_paths+=("$HOST_CONFIG_BACKUP_DIR")
source "$UPDATE_SCRIPT_DIR/installer/retention.sh"
if [[ -n "${PRE_H1_BACKUP:-}" ]]; then
  retained_paths+=("$PRE_H1_BACKUP.env")
  seal_recovery_batch "$UPDATE_SCRIPT_DIR" "$ROOT" transitioned "${retained_paths[@]}" \
    || warn 'Terminal pre-H1 backup receipt failed; recovery files will not expire automatically.'
  rm -f -- "$ROOT/.spaceworks-transition.json"
else
  seal_update_backups updated || warn 'Terminal backup receipt failed; recovery files will not expire automatically.'
fi
clear_update_journal
cleanup_run_once_jobs report-migration-repairs || warn "Could not remove finished start-up jobs."
expire_recovery_batches "$UPDATE_SCRIPT_DIR" "$ROOT" "${retained_paths[@]}" \
  || warn 'Private backup retention was refused; inspect the retained backups.'
finish_verified_release
say "Release update complete: $version."
[[ -z "$previous_version" || "$previous_version" == "$version" ]] || say "Make a new whole-server backup now: bash $(printf %q "$ROOT/scripts/backup-now.sh"). Older ones restore only on the release that made them; the last was $previous_version."
if [[ "$MODULE_REQUESTED" == 1 ]]; then
  change_modules || die "Release $version is healthy, but one or more module changes were not applied."
fi
say "Update complete: $version."
