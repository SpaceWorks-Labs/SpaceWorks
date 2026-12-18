#!/usr/bin/env bash
# Failed image deployment leaves forward migrations in place; never restore data here.
# This is the in-flight fallback of a failed update. The explicit --rollback path
# restores the database and matching host configuration before starting old images.
rollback_application_images() {
  UPDATE_ROLLBACK_PROVEN=0
  if [[ ! "$previous_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]]; then
    say "The update failed and the previous release is unknown. The pre-update backup is at backups/$backup_name."
    if "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}"; then
      say 'Application writers are stopped.'
    else
      warn 'Could not stop application writers. Check their status before attempting recovery.'
    fi
    say 'Run bash scripts/update.sh --rollback to check whether the backup can be restored.'
    return 1
  fi
  say "Update failed; rolling application containers back to $previous_version."
  export MAKERSPACE_IMAGE_TAG="$previous_version"
  "${COMPOSE[@]}" pull "${IMAGE_SERVICES[@]}" || \
    say "Could not refresh previous images; trying the host's cached copies."
  HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$previous_version"
  if ! install_producer_capability; then
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || true
    say 'Previous producer proof could not be installed; writers remain stopped.'
    return 1
  fi
  # --no-deps prevents old migrations from being applied to the forward schema.
  if "${COMPOSE[@]}" up -d --no-deps "${ROLLBACK_SERVICES[@]}" && refresh_update_proxy_edges && wait_for_backend; then
    printf '%s\n' "$previous_version" > "$VERSION_FILE" || return
    UPDATE_ROLLBACK_PROVEN=1
    say "Rollback complete: $previous_version is healthy."
    cleanup_run_once_jobs || warn "Could not remove finished rollback jobs."
    say "Database changes remain; backup retained at backups/$backup_name."
  else
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || true
    say "ERROR: automatic rollback to $previous_version failed."
    say 'Run scripts/update.sh --rollback to check whether the verified pre-update backup can be restored.'
    return 1
  fi
}
