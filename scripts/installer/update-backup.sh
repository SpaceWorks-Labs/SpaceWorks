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
  local markers=("$UPDATE_SCRIPT_DIR/../.spaceworks-release.json" "$ROOT/.spaceworks-managed-files.json")
  [[ -z "${BUNDLE_STAGE:-}" ]] || markers+=("$BUNDLE_STAGE/runtime/.spaceworks-release.json")
  for marker in "${markers[@]}"; do
    [[ -f "$marker" ]] || continue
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
  [[ "$release" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] || return 1
  expected="$(release_revision "$release")" || return 1
  before="$(cat "$VERSION_FILE" 2>/dev/null || true)"
  [[ "${3:-}" != installed || "$before" == "$release" ]] || return 1
  container="$(verified_backend_container "$expected")" || return 1
  for ((attempt=1; attempt<=attempts; attempt++)); do
    if timeout -k 2s 8s docker exec "$container" python -c "$backend_ready_probe" >/dev/null 2>&1; then
      after="$(cat "$VERSION_FILE" 2>/dev/null || true)"
      [[ "$before" == "$after" && "$container" == "$(verified_backend_container "$expected")" ]] || return 1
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
  [[ -z "${HOST_CONFIG_BACKUP_DIR:-}" || ! -d "$HOST_CONFIG_BACKUP_DIR" ]] || paths+=("$HOST_CONFIG_BACKUP_DIR")
  source "$UPDATE_SCRIPT_DIR/installer/retention.sh"
  seal_recovery_batch "$UPDATE_SCRIPT_DIR" "$ROOT" "$outcome" "${paths[@]}"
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
  # Write the dump first: POSIX sh pipelines otherwise hide a failed pg_dump behind gzip.
  "${COMPOSE[@]}" exec -T -e "SPACEWORKS_BACKUP_DATABASE=$backup_database" db sh -c \
    'set -e; umask 077; raw="/backups/'"$backup_name"'.raw"; trap '\''rm -f "$raw"'\'' EXIT; pg_dump -U "$POSTGRES_USER" "$SPACEWORKS_BACKUP_DATABASE" > "$raw"; test -s "$raw"; gzip -c "$raw" > "/backups/'"$backup_name"'"' \
    || die "Database backup failed; update cancelled."
  "${COMPOSE[@]}" exec -T db test -s "/backups/$backup_name" \
    || die "Database backup was not created; update cancelled."
  if [[ "$(uname -s)" == Linux ]]; then
    "${COMPOSE[@]}" exec -T db chown "$(id -u):$(id -g)" "/backups/$backup_name" \
      || die 'Cannot protect the private pre-update backup for its install owner.'
  fi
}

# An outside database has no bundled `db` container: dump it from the backend container with the
# version-matched pg_dump, then stream the file to backups/ and remove the working copy.
create_external_update_backup() {
  local container_path size url mode identity
  backup_name="pre-update-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
  container_path="/var/lib/spaceworks/ops/work/$backup_name"
  say "Creating database backup backups/$backup_name (outside database)."
  require_operation_capacity upgrade || die 'Measured peak capacity admission failed; update cancelled.'
  url="$(deployment_value SPACEWORKS_MAINTENANCE_DATABASE_URL | sed 's/\\\(.\)/\1/g')"
  mode="$(deployment_value DATABASE_MAINTENANCE_CONNECTION_MODE)"
  [[ -n "$url" ]] || die 'Set the direct or session database owner connection before upgrading.'
  identity="$SPACEWORKS_PRIVILEGED_TARGET_NAME|$SPACEWORKS_PRIVILEGED_TARGET_OID|$SPACEWORKS_PRIVILEGED_TARGET_UUID"
  size="$(SPACEWORKS_ROLLBACK_MAINTENANCE_URL="$url" DATABASE_CONNECTION_MODE="${mode:-direct}" "${COMPOSE[@]}" exec -T \
    -e SPACEWORKS_ROLLBACK_MAINTENANCE_URL -e DATABASE_CONNECTION_MODE "$APP_SERVICE" python - "$backup_name" "$identity" \
    < "$UPDATE_SCRIPT_DIR/installer/external-db-dump.py")" \
    || die 'Database backup failed; update cancelled. Check the database owner connection and the active database identity.'
  [[ "${size//$'\r'/}" =~ ^[0-9]{1,15}$ ]] || die 'Database backup did not report a size; update cancelled.'
  # The dump holds every record: create it private (the sealed-recovery check refuses group/other access).
  ( umask 077; "${COMPOSE[@]}" exec -T "$APP_SERVICE" cat "$container_path" > "$ROOT/backups/$backup_name" ) \
    || die 'Could not copy the database backup; update cancelled.'
  chmod 600 "$ROOT/backups/$backup_name" || die 'Cannot protect the private pre-update backup.'
  "${COMPOSE[@]}" exec -T "$APP_SERVICE" rm -f "$container_path" || true
  [[ -s "$ROOT/backups/$backup_name" ]] || die 'Database backup was not created; update cancelled.'
}
