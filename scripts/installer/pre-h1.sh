#!/usr/bin/env bash
# Narrow, versioned transition for a verified published, bundled pre-H1 release.
# Caller holds portable update and operation locks. Unknown layouts fail closed.
resolve_pre_h1_target() {
  BUNDLE_STAGE="$(mktemp -d "$ROOT/.spaceworks-update.XXXXXX")"
  version="$(python3 -I "$UPDATE_SCRIPT_DIR/installer/release-fetch.py" --repository "$SPACEWORKS_REPOSITORY" \
    --version "$1" --destination "$BUNDLE_STAGE")" || die 'Cannot verify the target release for the pre-H1 transition.'
  [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] \
    && [[ -z "$1" || "$version" == "$1" ]] || die 'Invalid verified pre-H1 target release.'
  validate_host_bundle "$BUNDLE_STAGE/runtime"
  export MAKERSPACE_IMAGE_TAG="$version"
}

pull_pre_h1_target() {
  docker pull "$MAKERSPACE_BACKEND_IMAGE:$version" || die 'Cannot pull the pre-H1 target backend image.'
  provision_update_recovery "$BUNDLE_STAGE" || die 'Cannot provision protected recovery tools for the target release.'
  if [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" != no ]]; then
    docker pull "$MAKERSPACE_FRONTEND_IMAGE:$version" || die 'Cannot pull the pre-H1 target website image.'
  fi
}

start_pre_h1_target() {
  local identity="$1" retry
  UPDATE_SCRIPT_DIR="$ROOT/scripts"
  COMPOSE=("$UPDATE_SCRIPT_DIR/spaceworks-compose.sh" bundled)
  export HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$version"
  printf -v retry 'SPACEWORKS_REPOSITORY=%q bash %q --version %q --no-module-changes' \
    "$SPACEWORKS_REPOSITORY" "$UPDATE_SCRIPT_DIR/update.sh" "$version"
  if [[ "${2:-}" == resume ]]; then
    "${COMPOSE[@]}" stop "$APP_SERVICE" "${WORKER_SERVICES[@]}" || die "Could not fence writers. Retry with: $retry"
  fi
  # Prove the original database before enabling the new release writers.
  SPACEWORKS_INITIALIZE_DATABASE_NAME="${identity%%|*}" SPACEWORKS_INITIALIZE_DATABASE_OID="${identity#*|}" \
    prepare_update_runtime || die "Pre-H1 migration failed. Retry with: $retry"
  if [[ "${2:-}" != resume ]]; then
    checkpoint_migrated_release "${identity%%|*}" "${identity#*|}" "" \
      || die "Could not record the pre-H1 migration checkpoint. Retry with: $retry"
  fi
  start_update_runtime || die "Pre-H1 startup failed. Retry with: $retry"
  refresh_update_proxy_edges || die "Pre-H1 edge startup failed. Retry with: $retry"
  verify_running_release "$version" || die "Pre-H1 revision or readiness verification failed. Retry with: $retry"
  source "$UPDATE_SCRIPT_DIR/setup-host-orchestration.sh"
  install_producer_capability || die "Could not install the producer proof. Retry with: $retry"
}

resume_pre_h1() {
  local journal="$1" facts target identity
  local refusal='An interrupted pre-H1 transition must be recovered from its private backup before any update or module change.'
  # Refuse before any other check reads a variable that an interrupted, unfinished layout never set (set -u).
  [[ -f "$journal" && ! -L "$journal" && -n "${OPS_DIR:-}" && -f "${OPS_DIR:-}/database-pointer.env" \
     && -f "$ROOT/scripts/spaceworks-compose.sh" && "${SPACEWORKS_OPERATION_LOCK_HELD:-0}" == 1 \
     && "${MODULE_ONLY:-0}" == 0 ]] || die "$refusal"
  check_only_stored_keys "$ROOT/.env"
  facts="$(python3 -I - "$journal" "$ROOT/.spaceworks-version" "$SPACEWORKS_REPOSITORY" 2>/dev/null <<'PY'
import json, re, sys
from pathlib import Path
record = json.loads(Path(sys.argv[1]).read_text())
if (record["schema_version"] != 1 or record["phase"] != "prepared" or record["repository"] != sys.argv[3]
        or Path(sys.argv[2]).read_text().strip() not in {record["release"], record["target"]}
        or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}", record["target"])
        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]{0,62}\|[1-9][0-9]*", record["identity"])
        or not re.fullmatch(r"pre-h1-[0-9]{8}T[0-9]{6}Z-[0-9]+\.dump", record["backup"])):
    sys.exit(1)
print(record["target"], record["identity"], record["backup"])
PY
  )" || die "$refusal"
  read -r target identity backup_name <<< "$facts"
  [[ -z "$REQUESTED_VERSION" || "$REQUESTED_VERSION" == "$target" ]] \
    || die "The prepared pre-H1 transition must finish with --version $target."
  PRE_H1_BACKUP="$ROOT/backups/$backup_name"
  [[ ! -L "$ROOT/backups" && ! -L "$PRE_H1_BACKUP" && -s "$PRE_H1_BACKUP" \
     && ! -L "$PRE_H1_BACKUP.env" && -s "$PRE_H1_BACKUP.env" ]] || die "$refusal"
  resolve_pre_h1_target "$target"
  pull_pre_h1_target
  start_pre_h1_target "$identity" resume
}

transition_pre_h1() {
  local journal="$ROOT/.spaceworks-transition.json"
  if [[ -e "$journal" || -L "$journal" ]]; then
    resume_pre_h1 "$journal"
    return
  fi
  [[ ! -f "$OPS_DIR/database-pointer.env" || ! -f "$ROOT/scripts/spaceworks-compose.sh" ]] || return 0
  local current layer stage old_identity active_name container image selector
  current="$(tr -d '[:space:]' < "$ROOT/.spaceworks-version")"
  layer="$(cat "$ROOT/.spaceworks-layer" 2>/dev/null || printf none)"
  [[ "$current" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ \
     && "$layer" == none && "$UPDATE_SCRIPT_DIR" != "$ROOT/scripts" \
     && "${MODULE_ONLY:-0}" == 0 && ! -e "$journal" ]] || die \
    'Unsupported or interrupted pre-H1 layout. Keep the old release and private data; restore its coordinated backup on a supervised full host before updating.'
  if grep -q '^x-spaceworks-host-orchestration:' "$ROOT/docker-compose.prod.yml"; then
    die 'H1 configuration with a missing wrapper/pointer is a recovery case, not a pre-H1 install. Recover its exact host records; never initialize a guessed pointer.'
  fi
  stage="$(mktemp -d "$ROOT/.spaceworks-legacy.XXXXXX")"
  # Fetch and verify the ACTUAL installed old release, including every Git blob.
  python3 "$UPDATE_SCRIPT_DIR/installer/release-fetch.py" --repository "$SPACEWORKS_REPOSITORY" \
    --version "$current" --destination "$stage" >/dev/null || die 'Cannot verify the installed legacy release.'
  cmp -s "$ROOT/docker-compose.prod.yml" "$stage/runtime/docker-compose.prod.yml" \
    || die 'Legacy Compose differs from the published release; recover with its matching host configuration.'
  [[ ! -e "$OPS_DIR/database-pointer.env" ]] || die 'Partial H1 state exists; use host recovery instead of legacy transition.'
  resolve_pre_h1_target "$REQUESTED_VERSION"
  refuse_release_downgrade
  local legacy=(docker compose --env-file "$ROOT/.env" -f "$ROOT/docker-compose.prod.yml")
  container="$("${legacy[@]}" ps -q backend)" || return
  image="$(docker inspect --format '{{.Config.Image}}' "$container")" || return
  [[ "$image" == "$MAKERSPACE_BACKEND_IMAGE:$current" ]] || die 'Legacy running image is not the proven release.'
  old_identity="$("${legacy[@]}" exec -T backend python -c "$(cat "$UPDATE_SCRIPT_DIR/installer/legacy-identity.py")")" || return
  [[ "$old_identity" =~ ^([A-Za-z_][A-Za-z0-9_$]{0,62})\|[1-9][0-9]*$ ]] || die 'Invalid legacy database identity.'
  active_name="${old_identity%%|*}"
  local configured_database
  configured_database="$(deployment_value POSTGRES_DB)"; configured_database="${configured_database:-makerspace_manager}"
  [[ "$active_name" == "$configured_database" ]] \
    || die 'Legacy DB is not its bundled bootstrap database; supervised recovery is required.'
  local previous_compose=("${COMPOSE[@]}")
  COMPOSE=("${legacy[@]}")
  check_container_names
  plan_key_backfill
  COMPOSE=("${previous_compose[@]}")
  [[ ! -L "$ROOT/backups" ]] || die 'The legacy backup directory cannot be a symlink.'
  mkdir -p "$ROOT/backups"; chmod 700 "$ROOT/backups"
  backup_name="pre-h1-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
  local backup="$ROOT/backups/$backup_name"
  COMPOSE=("${legacy[@]}")
  source "$UPDATE_SCRIPT_DIR/installer/capacity.sh"
  require_upgrade_capacity "$active_name" || die 'Insufficient pre-H1 database backup capacity.'
  SPACEWORKS_CAPACITY_LEGACY=1 require_operation_capacity upgrade || die 'Insufficient measured pre-H1 peak capacity.'
  pull_pre_h1_target
  image="$(MAKERSPACE_IMAGE_TAG="$version" "${legacy[@]}" config --format json | python3 -I -c \
    'import json, sys; print(json.load(sys.stdin)["services"]["backend"]["image"])')" \
    || die 'Cannot verify the image of the legacy Compose backend service.'
  [[ "$image" == "$MAKERSPACE_BACKEND_IMAGE:$version" ]] \
    || die 'The legacy Compose service cannot run the selected backup tooling image.'
  (umask 077; MAKERSPACE_IMAGE_TAG="$version" ROLLBACK_TOOLS="$BUNDLE_STAGE/runtime/scripts/installer" \
    create_rollback_snapshot "$active_name" "${old_identity#*|}" "") \
    || die 'Cannot snapshot the legacy database and its rollback watermarks.'
  COMPOSE=("${previous_compose[@]}")
  [[ -s "$backup" ]] || die 'Empty legacy backup; no transition was started.'
  cp -p "$ROOT/.env" "$backup.env"; chmod 600 "$backup.env"
  # Durable intent precedes all layout changes. It is deliberately never guessed away.
  (umask 077; python3 -I - "$journal" "$current" "$old_identity" <<'PY'
import json, os, sys
with open(sys.argv[1], 'x', encoding='utf-8') as handle:
    json.dump({'schema_version': 1, 'release': sys.argv[2], 'identity': sys.argv[3], 'phase': 'backed-up'}, handle)
    handle.flush(); os.fsync(handle.fileno())
PY
  )
  if [[ "${SPACEWORKS_OPERATION_LOCK_HELD:-0}" != 1 ]]; then
    local old_image_id host_gid
    old_image_id="$(docker inspect --format '{{.Image}}' "$container")" || return
    [[ "$old_image_id" =~ ^sha256:[0-9a-f]{64}$ ]] || die 'Cannot pin the verified legacy image for host lock provisioning.'
    host_gid="$(id -g)"
    docker run --rm --user 0:0 --network none --entrypoint sh \
      -v "$OPS_DIR:/ops" "$old_image_id" -c \
      "set -e; mkdir -p /ops/work; chown 10001:10001 /ops/work; chmod 700 /ops/work; touch /ops/operation.lock; chown 0:0 /ops/operation.lock; chmod 666 /ops/operation.lock; chown 0:$host_gid /ops; chmod 750 /ops"
    exec 8>"$OPS_DIR/operation.lock"
    flock -n 8 || die 'Another host operation acquired the newly provisioned lock.'
    SPACEWORKS_OPERATION_LOCK_HELD=1
  fi
  COMPOSE=("${legacy[@]}")
  prepare_host_bundle_snapshot
  save_release_rollback "$current" "$old_identity"
  COMPOSE=("${previous_compose[@]}")
  "${legacy[@]}" stop backend live worker beat

  COMPOSE=("${legacy[@]}")
  MAKERSPACE_IMAGE_TAG="$version" ROLLBACK_TOOLS="$BUNDLE_STAGE/runtime/scripts/installer" \
    check_update_backup_before_migration "$active_name" "${old_identity#*|}" ""
  COMPOSE=("${previous_compose[@]}")
  source "$UPDATE_SCRIPT_DIR/setup-question-input.sh"
  source "$UPDATE_SCRIPT_DIR/setup-write-environment.sh"
  source "$UPDATE_SCRIPT_DIR/installer/environment-continuity.sh"
  forward_installer_environment || die 'Could not preserve explicit deployment settings.'
  [[ -z "$(deployment_value MAKERSPACE_IMAGE_TAG)" ]] || persist_release_image_tag ''
  env_file_has SPACEWORKS_REPOSITORY "$ROOT/.env" || env_setting SPACEWORKS_REPOSITORY "$SPACEWORKS_REPOSITORY"
  for selector in SPACEWORKS_OPS_HOST_DIR SPACEWORKS_HOST_STATE_DIR; do
    env_file_has "$selector" "$ROOT/.env" || env_setting "$selector" "${!selector}"
  done
  source "$UPDATE_SCRIPT_DIR/retire-update-tombstone.sh"
  retire_update_tombstone
  apply_key_backfill
  backfill_absent_continuity_keys || die 'Could not add the missing encryption keys.'
  backfill_platform_staff_origin || die 'Could not add the platform sign-in origin.'
  local made
  env_file_has POSTGRES_APP_PASSWORD "$ROOT/.env" \
    || { made="$(rand_key 32)" && env_file_update "$ROOT/.env" "POSTGRES_APP_PASSWORD=$made"; } || die 'The database password could not be made and saved.'
  env_file_has SPACEWORKS_SCHEDULER_MODE "$ROOT/.env" || env_file_update "$ROOT/.env" SPACEWORKS_SCHEDULER_MODE=image
  env_file_has EVENT_STATION_PIN_PEPPER "$ROOT/.env" \
    || { made="$(rand_key 50)" && env_file_update "$ROOT/.env" "EVENT_STATION_PIN_PEPPER=$made"; } || die 'The station pepper could not be made and saved.'
  install_staged_host_bundle "$BUNDLE_STAGE/runtime"
  HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:$version"
  SPACEWORKS_HOST_CONFIG_BUILD=0
  source "$UPDATE_SCRIPT_DIR/setup-host-orchestration.sh"
  prepare_compose_wrapper --image-pulled
  source "$UPDATE_SCRIPT_DIR/installer/restore-key.sh"
  ensure_restore_key || die 'Could not make the restore key of this server.'
  (umask 077; python3 -I - "$journal" "$version" "$SPACEWORKS_REPOSITORY" "$backup_name" <<'PY'
import json, os, sys
from pathlib import Path
path = Path(sys.argv[1])
record = json.loads(path.read_text())
record.update(phase="prepared", target=sys.argv[2], repository=sys.argv[3], backup=sys.argv[4])
temporary = path.with_suffix(".tmp")
with temporary.open("x", encoding="utf-8") as handle:
    json.dump(record, handle)
    handle.flush(); os.fsync(handle.fileno())
temporary.replace(path)
PY
  )
  rm -rf -- "$stage"
  PRE_H1_BACKUP="$backup"
  start_pre_h1_target "$old_identity"
}
