#!/usr/bin/env bash
# Updater readiness and active-pointer SQL backup, under the held operation lock.
backend_ready_probe='
from http.client import HTTPConnection, HTTPException
from sys import exit

connection = HTTPConnection("localhost", 8000, timeout=3)
try:
    connection.request("GET", "/api/v1/health/readiness/")
    ready = connection.getresponse().status == 200
except (OSError, HTTPException, ValueError):
    ready = False
finally:
    connection.close()
exit(0 if ready else 1)
'

# The installed wrapper compares the settings and the server files with the digests that were recorded when
# they were last applied. A server from 0.9.x has no apply-settings.sh; there the record is made by
# init-host-orchestration.sh for the installed release.
settings_are_applied() {
  local message
  message="$("${COMPOSE[@]}" version 2>&1 >/dev/null)" && return 0
  case "$message" in
    *'digest drifted'*|*'record is missing or unreadable'*|*'changed since they were last applied'*) return 1 ;;
    *) printf '%s\n' "$message" >&2; die 'The installed Compose setup could not be checked. Nothing was changed.' ;;
  esac
}

require_applied_settings() {
  ! settings_are_applied || return 0
  die "The settings or a server file changed since they were last applied. Run: $(apply_settings_command)"
}

wait_for_backend() {
  local _
  for _ in $(seq 1 60); do
    if timeout -k 2s 8s "${COMPOSE[@]}" exec -T "$APP_SERVICE" python -c "$backend_ready_probe" \
      >/dev/null 2>&1; then
      return 0
    fi
    sleep 3
  done
  return 1
}

release_revision() {
  local release="$1" marker revision
  local markers=()
  [[ -z "${BUNDLE_STAGE:-}" ]] || markers+=("$BUNDLE_STAGE/runtime/.spaceworks-release.json")
  markers+=("$ROOT/.spaceworks-deployed-release.json" "$UPDATE_SCRIPT_DIR/../.spaceworks-release.json"
    "$ROOT/.spaceworks-managed-files.json")
  for marker in "${markers[@]}"; do
    [[ -f "$marker" && ! -L "$marker" ]] || continue
    revision="$(python3 -I -c 'import json,sys
with open(sys.argv[1], encoding="utf-8") as handle:
    facts = json.load(handle)
if facts.get("release") == sys.argv[2]:
    print(facts.get("commit", ""))' "$marker" "$release" 2>/dev/null)" || return 1
    if [[ "$revision" =~ ^[0-9a-f]{40}$ && "${revision:0:12}" == "${release##*.}" ]]; then
      printf '%s\n' "$revision"
      return 0
    fi
  done
  return 1
}

persist_verified_release() {
  local release="$1" target="$ROOT/.spaceworks-deployed-release.json" temporary
  [[ "${VERIFIED_RELEASE:-}" == "$release" && "${VERIFIED_REVISION:-}" =~ ^[0-9a-f]{40}$ ]] || return 1
  [[ ! -L "$target" ]] || return 1
  temporary="$(mktemp "$ROOT/.deploy-release.XXXXXX")" || return
  if ! printf '{"release":"%s","commit":"%s"}\n' "$release" "$VERIFIED_REVISION" > "$temporary" \
    || ! mv -fT -- "$temporary" "$target"; then
    rm -f -- "$temporary"
    return 1
  fi
}

verified_backend_container() {
  local expected="$1" container actual
  container="$(timeout -k 2s 10s "${COMPOSE[@]}" ps --quiet "$APP_SERVICE" 2>/dev/null)" || return 1
  [[ "$container" =~ ^[0-9a-f]{64}$ ]] || return 1
  actual="$(timeout -k 2s 10s docker inspect --type container \
    --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$container" 2>/dev/null)" || return 1
  [[ "$actual" == "$expected" ]] || return 1
  printf '%s\n' "$container"
}

verify_running_release() {
  local release="$1" expected container attempts="${2:-60}" attempt before after
  VERIFIED_RELEASE= VERIFIED_REVISION=
  [[ "$release" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] || return 1
  expected="$(release_revision "$release")" || return 1
  before="$(cat "$VERSION_FILE" 2>/dev/null || true)"
  [[ "${3:-}" != installed || "$before" == "$release" ]] || return 1
  container="$(verified_backend_container "$expected")" || return 1
  for ((attempt=1; attempt<=attempts; attempt++)); do
    if timeout -k 2s 8s docker exec "$container" python -c "$backend_ready_probe" >/dev/null 2>&1; then
      after="$(cat "$VERSION_FILE" 2>/dev/null || true)"
      [[ "$before" == "$after" && "$container" == "$(verified_backend_container "$expected")" ]] || return 1
      VERIFIED_RELEASE="$release" VERIFIED_REVISION="$expected"
      return 0
    fi
    if ((attempt < attempts)); then sleep 3; fi
  done
  return 1
}

seal_update_backups() {
  local outcome="$1" paths=()
  [[ -n "${backup_name:-}" && -s "$ROOT/backups/$backup_name" ]] || return 0
  paths+=("$ROOT/backups/$backup_name")
  [[ ! -f "$ROOT/backups/$backup_name.state.json" ]] || paths+=("$ROOT/backups/$backup_name.state.json")
  [[ -z "${HOST_CONFIG_BACKUP_DIR:-}" || ! -d "$HOST_CONFIG_BACKUP_DIR" ]] || paths+=("$HOST_CONFIG_BACKUP_DIR")
  source "$UPDATE_SCRIPT_DIR/installer/retention.sh"
  seal_recovery_batch "$UPDATE_SCRIPT_DIR" "$ROOT" "$outcome" "${paths[@]}"
}

# The snapshot helper is the selected release's code and runs in the selected release's image:
# an installed image has only its own packages (0.9.x has no config.cloud_database).
pull_target_backend() {
  local image="$MAKERSPACE_BACKEND_IMAGE:$version" expected actual
  docker pull "$image" \
    || die "Could not download release $version. Nothing was changed: ${current:-the installed release} still runs. Check the internet connection and free disk space, then run the same command again."
  # Catches a wrong image before it gets the database owner password. It is no signature check.
  expected="$(release_revision "$version")" \
    || die "The files of release $version do not name its commit. Nothing was changed."
  actual="$(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$image")" \
    && [[ "${actual%$'\r'}" == "$expected" ]] \
    || die "The downloaded image of release $version was not built from the commit of that release. Nothing was changed: ${current:-the installed release} still runs."
}

# An interrupted run can leave a readable copy of the database. The update lock is held: no run owns it.
remove_stale_snapshot_files() {
  [[ -d "$ROOT/backups" && ! -L "$ROOT/backups" ]] || return 0
  find "$ROOT/backups" -maxdepth 1 -type f \
    \( -name '.rollback-backup.??????' -o -name '.rollback-state.??????' \) -delete
}

# The installed Compose files and their record are still checked by the installed image.
snapshot_with_target_image() {
  MAKERSPACE_IMAGE_TAG="$version" HOST_CONFIG_IMAGE="${current:+$MAKERSPACE_BACKEND_IMAGE:$current}" \
    create_rollback_snapshot "$@"
}

create_update_backup() {
  [[ ! -L "$ROOT/backups" ]] || die 'The backup directory cannot be a symlink.'
  mkdir -p "$ROOT/backups"
  chmod 700 "$ROOT/backups"
  if [[ "$(deployment_value SPACEWORKS_DATABASE)" == external ]]; then
    create_external_update_backup
    return
  fi
  ${COMPOSE[@]+"${COMPOSE[@]}"} up -d --wait db
  backup_name="pre-update-$(date -u +%Y%m%dT%H%M%SZ)-$$.sql.gz"
  say "Creating database backup backups/$backup_name."
  # Restore can switch to a sibling DB; POSTGRES_DB still names the original bootstrap DB.
  backup_database="$("${COMPOSE[@]}" exec -T "$APP_SERVICE" python -c \
    "$(cat "$UPDATE_SCRIPT_DIR/restore-database-identity.py")" --active-name)"
  backup_database="$(printf '%s' "$backup_database" | tr -d '\r\n')"
  [[ "$backup_database" =~ ^[A-Za-z_][A-Za-z0-9_$]{0,62}$ ]] \
    || die "The active database pointer has an invalid database name; update cancelled."
  source "$UPDATE_SCRIPT_DIR/installer/capacity.sh"
  require_upgrade_capacity "$backup_database" || die 'Insufficient verified capacity; update cancelled.'
  require_operation_capacity upgrade || die 'Measured peak capacity admission failed; update cancelled.'
  [[ "$backup_database" == "$SPACEWORKS_PRIVILEGED_TARGET_NAME" ]] || die 'The backup database changed.'
  pull_target_backend
  snapshot_with_target_image "$backup_database" "$SPACEWORKS_PRIVILEGED_TARGET_OID" "$SPACEWORKS_PRIVILEGED_TARGET_UUID" \
    || die 'Cannot snapshot the database and its rollback watermarks. Update cancelled.'
}

# Use the outside database's direct or session owner connection and matching pg_dump.
create_external_update_backup() {
  backup_name="pre-update-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
  say "Creating database backup backups/$backup_name (outside database)."
  require_operation_capacity upgrade || die 'Measured peak capacity admission failed; update cancelled.'
  pull_target_backend
  ( umask 077; snapshot_with_target_image "$SPACEWORKS_PRIVILEGED_TARGET_NAME" "$SPACEWORKS_PRIVILEGED_TARGET_OID" \
    "$SPACEWORKS_PRIVILEGED_TARGET_UUID" ) || die 'Cannot snapshot the outside database. Check the owner connection and database identity.'
}

# Complete migrations and installer-owned repairs while the runtime writers are stopped.
prepare_update_runtime() {
  local infrastructure=() jobs=(orchestration-ready) service container result
  case "$(deployment_value SPACEWORKS_REDIS)" in
    ''|bundled) infrastructure+=(redis) ;;
  esac
  if [[ "$(deployment_value SPACEWORKS_STORAGE)" != external ]]; then
    jobs+=(createbuckets)
  fi
  if bundled_scanner_selected; then infrastructure+=(clamav); fi
  if (("${#infrastructure[@]}")); then
    "${COMPOSE[@]}" up -d --wait "${infrastructure[@]}" || return
  fi
  "${COMPOSE[@]}" up -d "${jobs[@]}" || { explain_migration_memory; return 1; }
  for service in "${jobs[@]}"; do
    container="$("${COMPOSE[@]}" ps -a -q "$service")" || return
    [[ "$container" =~ ^[0-9a-f]{64}$ ]] || return 1
    result="$(docker wait "$container")" || return
    [[ "$result" == 0 ]] || { explain_migration_memory; return 1; }
  done
  recompute_storage_once
  local handles="$ROOT/.spaceworks-handles-claimed-0.12.0"
  if [[ ! -e "$handles" ]]; then
    say "Giving existing accounts their username as profile handle where it is free (one-off)."
    if "${COMPOSE[@]}" run --rm --no-deps -T "$APP_SERVICE" --role management python manage.py claim_default_handles; then
      : > "$handles"
    else
      warn "Handle backfill did not finish; run 'python manage.py claim_default_handles' with the management role."
    fi
  fi
  # No marker file: a second run changes nothing, and a restored older database is cleaned again.
  if ! "${COMPOSE[@]}" run --rm --no-deps -T "$APP_SERVICE" --role management python manage.py erase_purged_card_details; then
    warn "Card erasure did not finish; run 'python manage.py erase_purged_card_details' with the management role."
  fi
}

start_update_runtime() {
  local configured service services=()
  configured="$("${COMPOSE[@]}" config --services)" || return
  while IFS= read -r service; do
    case "$service" in
      ''|db|redis|minio|clamav|orchestration-init|migrate|orchestration-ready|createbuckets) ;;
      *) services+=("$service") ;;
    esac
  done <<< "$configured"
  [[ " ${services[*]} " == *" $APP_SERVICE "* ]] || return 1
  # Dependencies and migrations have already completed. Wait for the new
  # containers before completion checks inspect their health state.
  "${COMPOSE[@]}" up -d --no-deps --remove-orphans --wait --wait-timeout 300 "${services[@]}"
}
