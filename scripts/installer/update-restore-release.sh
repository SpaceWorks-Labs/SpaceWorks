#!/usr/bin/env bash
# Explicit rollback runs under update.lock and operation.lock.

save_release_rollback() {
  local prior="$1" identity="$2"
  [[ -n "$prior" ]] || return 0
  source "$UPDATE_SCRIPT_DIR/installer/retention.sh"
  MAKERSPACE_IMAGE_TAG="$prior" private_retention_tool "$UPDATE_SCRIPT_DIR" "$ROOT" update-rollback-record.py \
    prepare /retention-root "$SPACEWORKS_REPOSITORY" "$prior" "$version" "$identity" \
    "$backup_name" "${HOST_CONFIG_BACKUP_DIR##*/}" || die 'Could not verify and record the pre-update rollback backup.'
}

persist_release_image_tag() {
  local tag="$1" temporary
  temporary="$(mktemp "$ROOT/.deploy-image-tag.XXXXXX")" || return
  if ! {
    sed '/^MAKERSPACE_IMAGE_TAG=/d' "$ROOT/.env" && { [[ -z "$tag" ]] || printf 'MAKERSPACE_IMAGE_TAG=%s\n' "$tag"; }
  } > "$temporary" || ! mv -f -- "$temporary" "$ROOT/.env"; then
    rm -f -- "$temporary"
    return 1
  fi
}

rollback_record() {
  local mount="$ROOT:/install" tools="${ROLLBACK_TOOLS:-$UPDATE_SCRIPT_DIR/installer}" stdin=()
  case "$1" in
    verify|reconciliation-status) mount+=:ro ;;
    reconcile) stdin=(-i) ;;
  esac
  docker run --rm "${stdin[@]}" --user 0:0 --network none --entrypoint python \
    -v "$mount" -v "$tools:/tools:ro" "$rollback_image" \
    /tools/update-rollback-record.py "$1" /install "$SPACEWORKS_REPOSITORY" "${@:2}"
}

rollback_require_image() {
  docker image inspect "$1" >/dev/null 2>&1 || docker pull "$1" >/dev/null
}

rollback_check_container() {
  local container image
  container="$("${COMPOSE[@]}" ps -q "$1")" || return
  image="$(docker inspect --format '{{.Config.Image}}' "$container")" || return
  [[ "$image" == "$2:$prior" ]]
}

rollback_database_step() {
  local action="$1" url mode volumes=()
  if [[ "$(deployment_value SPACEWORKS_DATABASE)" == external ]]; then
    url="$(deployment_value SPACEWORKS_MAINTENANCE_DATABASE_URL | sed 's/\\\(.\)/\1/g')"
    mode="$(deployment_value DATABASE_MAINTENANCE_CONNECTION_MODE)"
    [[ -n "$url" ]] || return 1
    [[ "$action" != snapshot ]] || volumes=(-v "$2:/rollback-current.dump")
    SPACEWORKS_ROLLBACK_MAINTENANCE_URL="$url" DATABASE_CONNECTION_MODE="${mode:-direct}" "${COMPOSE[@]}" run --rm --no-deps -T \
      --user 0:0 --entrypoint python -e SPACEWORKS_ROLLBACK_MAINTENANCE_URL -e DATABASE_CONNECTION_MODE \
      -v "$ROOT/backups/$backup_name:/rollback.dump:ro" -v "$ROLLBACK_TOOLS:/rollback:ro" "${volumes[@]}" \
      backend /rollback/update-restore-external.py "$action" "$name" "$oid" "$uuid"
  elif [[ "$action" == snapshot ]]; then
    docker exec -e "SPACEWORKS_ROLLBACK_DATABASE=$name" "$db_container" sh -c \
      'pg_dump --format=custom -U "$POSTGRES_USER" "$SPACEWORKS_ROLLBACK_DATABASE"' > "$2"
  else
    docker exec -i "$db_container" sh -s -- "$action" "$backup_name" "$name" "$oid" "$uuid" \
      "$(cat "$ROLLBACK_TOOLS/update-restore-reset.sql")" "$(cat "$ROLLBACK_TOOLS/update-restore-check.sql")" \
      < "$ROLLBACK_TOOLS/update-restore-db.sh"
  fi
}

preserve_pre_rollback_database() {
  local snapshot="$ROOT/backups/before-rollback-${backup_name%%.*}.dump" temporary
  [[ ! -L "$snapshot" ]] || return 1
  [[ ! -e "$snapshot" ]] || { [[ -f "$snapshot" && -s "$snapshot" ]]; return; }
  temporary="$(mktemp "$ROOT/backups/.rollback-dump.XXXXXX")" || return
  if ! rollback_database_step snapshot "$temporary" || [[ ! -s "$temporary" ]] \
    || ! mv -fT -- "$temporary" "$snapshot"; then
    rm -f -- "$temporary"
    return 1
  fi
  say "Kept the database as it stood before rollback at backups/${snapshot##*/}."
}

mark_release_rollback_active() {
  local marker
  [[ ! -L "$ROOT/.spaceworks-rollback-active" ]] || die 'The active rollback marker is redirected.'
  marker="$(mktemp "$ROOT/.deploy-rollback.XXXXXX")"
  printf '%s\n' "${BUNDLE_STAGE##*/}" > "$marker"
  chmod 644 "$marker"
  mv -fT -- "$marker" "$ROOT/.spaceworks-rollback-active"
  ROLLBACK_IN_PROGRESS=1
}

rollback_retire_h1() {
  # Save the H1-only authority issued by the forward transition. The original
  # release has no database pointer, topology proof or restore marker.
  docker run --rm --user 0:0 --network none --entrypoint sh \
    -v "$OPS_DIR:/ops" -v "$HOST_STATE_DIR:/state" "$rollback_image" -eu -c '
    ops_archive="/ops/rolled-back-$1"; state_archive="/state/rolled-back-$1"
    umask 077
    mkdir -p "$ops_archive" "$state_archive"
    for file in /ops/database-pointer.env /ops/compose-topology*.json; do
      if [ -f "$file" ]; then mv -- "$file" "$ops_archive/"; fi
    done
    for file in /state/public/restore-marker.json /state/public/producer-capability.json; do
      if [ -f "$file" ]; then mv -- "$file" "$state_archive/"; fi
    done
  ' sh "$backup_name"
}

rollback_restore_host() {
  source "$ROLLBACK_TOOLS/bundle-transaction.sh"
  UPDATE_SCRIPT_DIR="${ROLLBACK_TOOLS%/installer}"
  HOST_RECORD_SNAPSHOT_IMAGE="$rollback_image"
  HOST_CONFIG_SNAPSHOT_READY=1
  rollback_host_configuration || die 'Could not restore the previous host files. Writers remain stopped.'
  unset SPACEWORKS_COMPOSE_LAYER SPACEWORKS_COMPOSE_BUILD_LAYER
  COMPOSE=("$ROOT/scripts/spaceworks-compose.sh" bundled)
  if [[ -z "$uuid" ]]; then
    rollback_retire_h1 || die 'Could not archive the H1 host records. Writers remain stopped.'
    COMPOSE=(docker compose --env-file "$ROOT/.env" -f "$ROOT/docker-compose.prod.yml")
    backend_ready_probe="${backend_ready_probe/health\/readiness\//health\/}"
    persist_release_image_tag "$prior" || die 'Could not pin the previous release tag.'
    local proof
    proof="$("${COMPOSE[@]}" run --rm --no-deps -T --entrypoint python "$APP_SERVICE" -c \
      "$(cat "$ROLLBACK_TOOLS/legacy-identity.py")")" || die 'Cannot prove the restored legacy database.'
    [[ "${proof//$'\r'/}" == "$identity" ]] || die 'The previous application points to a different database.'
    return
  fi
  export HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$prior"
  source "$ROOT/scripts/setup-host-orchestration.sh"
  admit_privileged_target "$UPDATE_SCRIPT_DIR" offline || die 'Cannot prove the restored database.'
  [[ "$identity" == "$SPACEWORKS_PRIVILEGED_TARGET_NAME|$SPACEWORKS_PRIVILEGED_TARGET_OID|$SPACEWORKS_PRIVILEGED_TARGET_UUID" ]] \
    || die 'The previous application points to a different database.'
  install_producer_capability || die 'Could not install the previous producer proof. Writers remain stopped.'
}

abort_release_rollback() {
  "${COMPOSE[@]}" start "$APP_SERVICE" "${WORKER_SERVICES[@]}" && wait_for_backend && refresh_update_proxy_edges \
    || die 'rollback_abort_failed: Could not restart the current release after declining rollback.'
  rollback_record abort || die 'rollback_abort_failed: The current release is running but the abort could not be recorded.'
  rm -f -- "$ROOT/.spaceworks-rollback-active"
  ROLLBACK_IN_PROGRESS=0
  say "Rollback declined. Release $installed is running. Recorded in deployment.log."
}

verify_rollback_reconciliation() {
  local template status=0
  if [[ -n "$RECONCILIATION_FILE" ]]; then
    [[ -f "$RECONCILIATION_FILE" && ! -L "$RECONCILIATION_FILE" ]] \
      && rollback_record reconcile "$(id -u)" < "$RECONCILIATION_FILE" 2>/dev/null \
      || die 'rollback_reconciliation_unverified: Supply a resolution reference for every sealed report item.'
  fi
  template="$(rollback_record reconciliation-status)" || status=$?
  if [[ "$status" == 10 ]]; then
    ROLLBACK_RECONCILIATION_REQUIRED=1
    printf 'After reconciling the items in %s, save this JSON with a reconciliation reference for each item:\n%s\n' \
      "$report" "$template" >&2
    printf 'Record the resolution and finish with: SPACEWORKS_UPDATE_INSTALL_DIR=%q SPACEWORKS_OPS_HOST_DIR=%q SPACEWORKS_HOST_STATE_DIR=%q bash %q --rollback --complete-reconciliation /path/to/resolution.json\n' \
      "$ROOT" "$OPS_DIR" "$HOST_STATE_DIR" "$BUNDLE_STAGE/scripts/update.sh" >&2
    die 'rollback_reconciliation_required: Writers remain stopped until all money items are reconciled.'
  fi
  [[ "$status" == 0 ]] || die 'rollback_state_unverified: Cannot verify reconciliation. Writers remain stopped.'
  if [[ -n "$template" ]]; then
    local restored_digest
    [[ "$template" =~ ^[0-9a-f]{64}$ ]] \
      && restored_digest="$(rollback_state_run reconcile "$name" "$oid" "$uuid" "$report" "$template")" \
      && [[ "${restored_digest//$'\r'/}" == "$template" ]] \
      || die 'rollback_reconciliation_unverified: Could not reconcile the restored ledger. Writers remain stopped.'
    ledger_proof=("$template")
  fi
}

restore_previous_release() {
  local facts prior target identity host phase name oid uuid edge=frontend db_container live_proof marker report loss_status=0
  local ledger_proof=()
  local refusal='rollback_backup_unverified: No verified pre-update backup for this deployment.'
  [[ -f "$ROOT/.spaceworks-rollback.json" && ! -L "$ROOT/.spaceworks-rollback.json" ]] || die "$refusal"
  [[ "${SPACEWORKS_OPERATION_LOCK_HELD:-0}" == 1 ]] || die 'Release rollback requires the shared Linux host operation lock.'
  [[ ! -e "$ROOT/.spaceworks-import-pending.json" && ! -L "$ROOT/.spaceworks-import-pending.json" ]] \
    || die 'A database import is pending. Finish its recovery before rolling back a release.'
  local installed
  [[ -f "$VERSION_FILE" && ! -L "$VERSION_FILE" ]] || die "$refusal"
  installed="$(cat "$VERSION_FILE")"
  [[ "$installed" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] || die "$refusal"
  rollback_image="$MAKERSPACE_BACKEND_IMAGE:$installed"
  facts="$(rollback_record verify)" || die "$refusal"
  read -r prior target identity backup_name host phase <<< "$facts"
  [[ -z "$RECONCILIATION_FILE" || "$phase" == restored ]] \
    || die 'rollback_reconciliation_unverified: The verified backup must already be restored.'
  IFS='|' read -r name oid uuid <<< "$identity"
  HOST_CONFIG_BACKUP_DIR="$ROOT/backups/$host"
  [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" != no ]] || edge=api-edge
  rollback_require_image "$MAKERSPACE_BACKEND_IMAGE:$prior" || die 'The previous backend image is unavailable.'
  if [[ "$edge" == frontend ]]; then
    rollback_require_image "$MAKERSPACE_FRONTEND_IMAGE:$prior" || die 'The previous website image is unavailable.'
  fi
  # Keep the current rollback helpers readable while restoring the old runtime files.
  local active_stage="$ROOT/.spaceworks-rollback-active"
  if [[ -f "$active_stage" && ! -L "$active_stage" ]]; then
    marker="$(cat "$active_stage")"
    if [[ "$marker" =~ ^\.spaceworks-update\.[A-Za-z0-9]+$ && ! -L "$ROOT/$marker" &&
          "$UPDATE_SCRIPT_DIR" == "$ROOT/$marker/scripts" ]]; then
      BUNDLE_STAGE="$ROOT/$marker"
    fi
  fi
  if [[ -z "$BUNDLE_STAGE" ]]; then
    BUNDLE_STAGE="$(mktemp -d "$ROOT/.spaceworks-update.XXXXXX")"
    cp -a -- "$UPDATE_SCRIPT_DIR" "$BUNDLE_STAGE/scripts"
  fi
  ROLLBACK_TOOLS="$BUNDLE_STAGE/scripts/installer"
  export MAKERSPACE_IMAGE_TAG="$installed"
  if [[ "$phase" != restored ]]; then
    if [[ -f "$OPS_DIR/database-pointer.env" ]]; then
      if [[ -z "$uuid" && "$phase" == restoring ]]; then
        live_proof="$("${COMPOSE[@]}" run --rm --no-deps -T --entrypoint python "$APP_SERVICE" -c \
          "$(cat "$UPDATE_SCRIPT_DIR/restore-database-identity.py")" --pre-h1-active-proof)" \
          || die 'Cannot prove the active legacy database for rollback.'
      else
        admit_privileged_target "$UPDATE_SCRIPT_DIR" offline || die 'Cannot prove the active database for rollback.'
        live_proof="$SPACEWORKS_PRIVILEGED_TARGET_NAME|$SPACEWORKS_PRIVILEGED_TARGET_OID|$SPACEWORKS_PRIVILEGED_TARGET_UUID"
        [[ -n "$uuid" ]] || live_proof="${live_proof%|*}"
      fi
      [[ "$identity" == "${live_proof//$'\r'/}" ]] || die 'The active database changed since the pre-update backup.'
    elif [[ -z "$uuid" ]]; then
      COMPOSE=(docker compose --env-file "$ROOT/.env" -f "$ROOT/docker-compose.prod.yml")
    else
      die 'The active database pointer is missing.'
    fi
    if [[ "$(deployment_value SPACEWORKS_DATABASE)" != external ]]; then
      db_container="$("${COMPOSE[@]}" ps -q db)" || die 'Could not locate the active PostgreSQL container.'
      [[ "$db_container" =~ ^[0-9a-f]{64}$ ]] || die 'Could not prove the active PostgreSQL container.'
    fi
    [[ "$phase" != prepared ]] || check_rollback_loss preview
    rollback_database_step verify || die "$refusal"
    mark_release_rollback_active
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || die 'Could not fence the deployment writers.'
    if [[ "$phase" == prepared ]]; then
      # The second read captures transactions committed between the preview and fencing.
      check_rollback_loss preserve || loss_status=$?
      if [[ "$loss_status" == 65 ]]; then
        abort_release_rollback
        exit 65
      fi
      [[ "$loss_status" == 0 ]] || die 'rollback_state_unverified: Could not preserve the rollback report.'
      rollback_record restoring || die 'Could not open the deployment rollback log.'
    fi
    say "Restoring backups/$backup_name and returning to $prior. Changes made after the backup will be lost."
    preserve_pre_rollback_database || die 'Could not preserve the current database. Writers remain stopped.'
    rollback_database_step restore || die 'Database rollback did not report success. Writers remain stopped.'
    rollback_record restored || die 'The database was restored but writing the deployment rollback log failed.'
  else
    mark_release_rollback_active
    if [[ -z "$uuid" ]] && ! grep -q '^x-spaceworks-host-orchestration:' "$ROOT/docker-compose.prod.yml"; then
      COMPOSE=(docker compose --env-file "$ROOT/.env" -f "$ROOT/docker-compose.prod.yml")
    fi
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || die 'Could not fence the deployment writers.'
  fi
  export MAKERSPACE_IMAGE_TAG="$prior"
  rollback_restore_host
  deployment_services
  report="$(rollback_report_path)"
  rollback_state_run apply "$name" "$oid" "$uuid" "$report" \
    || die 'rollback_state_unverified: Could not replay authority or record reconciliation. Writers remain stopped.'
  verify_rollback_reconciliation
  "${COMPOSE[@]}" up -d --pull never --no-deps --force-recreate "$APP_SERVICE" \
    && rollback_check_container "$APP_SERVICE" "$MAKERSPACE_BACKEND_IMAGE" && wait_for_backend \
    && refresh_update_proxy_edges || {
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || true
    die 'The restored release failed to start. Writers remain stopped.'
  }
  if [[ "$edge" == frontend ]]; then
    rollback_check_container "$edge" "$MAKERSPACE_FRONTEND_IMAGE" || die 'The website did not start on the pinned image.'
  fi
  "${COMPOSE[@]}" up -d --pull never --no-deps --force-recreate "${WORKER_SERVICES[@]}" \
    || die 'Could not start the previous release workers.'
  marker="$(mktemp "$ROOT/.deploy-version.XXXXXX")"
  printf '%s\n' "$prior" > "$marker"
  chmod 644 "$marker"
  mv -f -- "$marker" "$VERSION_FILE"
  rm -f -- "$ROOT/.spaceworks-transition.json" "$ROOT/.spaceworks-rollback-active"
  rollback_record complete "${ledger_proof[@]}" || die 'The previous release is running but writing the deployment rollback log failed.'
  ROLLBACK_IN_PROGRESS=0
  say "Rollback complete: $prior. Recorded in deployment.log."
}
