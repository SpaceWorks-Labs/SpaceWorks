#!/usr/bin/env bash
# Release-to-release schema and rollback assertions, sourced by install-rehearsal.sh.

same_data() {  # before after: users never drop, admin and makerspaces kept
  python3 -c 'import json, sys
b, a = (json.loads(v) for v in sys.argv[1:])
sys.exit(not (a["users"] >= b["users"] and a["admin"] and a["spaces"] == b["spaces"] and b["spaces"]))' "$1" "$2"
}

old_dirs() {  # The 0.9.x Compose wrapper reads its host directories from the environment.
  SPACEWORKS_OPS_HOST_DIR=/var/lib/sw-sw-upgrade/ops SPACEWORKS_HOST_STATE_DIR=/var/lib/sw-sw-upgrade/host "$@"
}

release_schema() {  # PostgreSQL emits fresh restriction tokens on some patch releases.
  compose_in "$1" exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" --schema-only "$POSTGRES_DB"' \
    | sed -E '/^\\(un)?restrict /d'
}

release_columns() {
  compose_in "$1" exec -T db sh -c 'psql -X -At -F "|" -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
SELECT n.nspname, c.relname, a.attname,
       a.attnotnull AND NOT a.atthasdef AND a.attidentity = '' AND a.attgenerated = ''
FROM pg_catalog.pg_attribute a
JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE a.attnum > 0 AND NOT a.attisdropped AND c.relkind IN ('r', 'p')
  AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
ORDER BY 1, 2, 3;
SQL
}

check_release_columns() {
  python3 - "$LOGS/old-columns.txt" "$LOGS/new-columns.txt" <<'PY'
from pathlib import Path
import sys

def inventory(path):
    return {tuple(line.rsplit('|', 1)[0].split('|')): line.endswith('|t')
            for line in Path(path).read_text().splitlines()}

# Columns a default cannot express, each with the reason an old release's insert is safe or impossible.
NAMED = {
    # events 0115: the trigger events_certificate_fill_event fills it from the registration.
    ('public', 'events_eventattendancecertificate', 'event_id'),
    # 0.9.3 inserts frozen_tenant_recipients and superadmin_access_at_decision, which tenant_migration
    # 0013 renamed and removed: its insert cannot succeed with or without a default here.
    ('public', 'tenant_migration_tenantdumpcapture', 'tenant_recipients'),
}
before, after = map(inventory, sys.argv[1:])
assert ('public', 'accounts_user', 'id') in before and ('public', 'accounts_user', 'id') in after
old_tables = {key[:2] for key in before}
missing = sorted('.'.join(key) for key in after.keys() - before.keys() - NAMED
                 if key[:2] in old_tables and after[key])
if missing:
    sys.exit('New required columns without a database default on previous-release tables:\n' + '\n'.join(missing))
PY
}

rollback_rows() {
  manage_py "$1" 'import json; from django.apps import apps; from django.contrib.auth import get_user_model as U
M = apps.get_model("makerspaces", "MakerspaceMembership")
print("ROLLBACK_ROWS" + json.dumps({"users": list(U().objects.order_by("username").values_list("username", flat=True)),
    "grants": list(M._base_manager.filter(user__username="rehearsal-staff").order_by("pk").values_list(
        "makerspace__slug", "role", "assigned_role__slug", "status"))}))' | sed -n 's/^ROLLBACK_ROWS//p' | tail -n 1
}

old_image_is_pinned() {
  local dir="$1" backend frontend
  backend="$(old_dirs compose_in "$dir" ps -q backend)" || return
  frontend="$(old_dirs compose_in "$dir" ps -q frontend)" || return
  [[ "$(docker inspect --format '{{.Config.Image}}' "$backend")" == "$MAKERSPACE_BACKEND_IMAGE:$OLD_VERSION" &&
     "$(docker inspect --format '{{.Config.Image}}' "$frontend")" == "$MAKERSPACE_FRONTEND_IMAGE:$OLD_VERSION" ]]
}

rollback_refused() {
  local log="$1" dir="$2" status=0
  bash "$dir/scripts/update.sh" --rollback > "$LOGS/$log.log" 2>&1 || status=$?
  [[ "$status" == 1 ]] && grep -q 'rollback_backup_unverified:' "$LOGS/$log.log"
}

rollback_menu_refused() {
  local dir="$1" status=0
  printf '8\ny\n' > "$LOGS/rollback-menu-input"
  SPACEWORKS_INSTALL_TEST_MODE=1 SPACEWORKS_INSTALL_TEST_TTY="$LOGS/rollback-menu-input" \
    pipe_install rollback-menu "$dir" || status=$?
  [[ "$status" == 1 ]] && grep -q 'rollback_backup_unverified:' "$LOGS/rollback-menu.log"
}

rollback_activity_refused() {
  local dir="$1" status=0
  bash "$dir/scripts/update.sh" --rollback > "$LOGS/rollback-activity.log" 2>&1 || status=$?
  [[ "$status" == 65 ]] && grep -q '^rollback_post_update_activity: .*Roll forward' "$LOGS/rollback-activity.log" \
    && [[ ! -e "$dir/.spaceworks-rollback-active" ]]
}

rollback_menu_clean() {
  local dir="$1"
  printf '8\ny\n' > "$LOGS/rollback-menu-clean-input"
  SPACEWORKS_INSTALL_TEST_MODE=1 SPACEWORKS_INSTALL_TEST_TTY="$LOGS/rollback-menu-clean-input" \
    pipe_install rollback-menu-clean "$dir"
}

capture_new_columns() { release_columns "$1" > "$LOGS/new-columns.txt"; }

update_backup_keeps_staff() {
  local dump="$1"
  python3 - "$dump" <<'PY'
import gzip
import json
from pathlib import Path
import sys

dump = Path(sys.argv[1])
with gzip.open(dump, "rb") as archive:
    assert b"PostgreSQL database dump" in archive.read(200)
state = json.loads(dump.with_name(dump.name + ".state.json").read_text())
assert (state["schema"], state["backup"]) == (2, dump.name)
marks = {tuple(table["relation"]): table["marks"] for table in state["tables"]}
assert marks["public", "makerspaces_makerspacemembership"]["count"] >= 2
assert marks["public", "accounts_user"]["count"] >= 2
assert "count" in marks["public", "payments_payment"]
assert "max_id" in marks["public", "audit_auditlog"]
PY
}

# A check that depends on a step that already failed proves nothing: it is listed, not run.
skip_check() { echo "SKIP  $1 ($2)"; }

# What the guard saw, for the operator of the rehearsal: the refusal line names the tables.
rollback_refusal_line() { grep -h -E '^rollback_(post_update_activity|unclassified_tables):' "$LOGS"/*.log | sort -u; }

rollback_scenario() {  # Runs after the same 0.9.3 install and upgrade used by upgrade_scenario.
  local dir="$1" old_rows="$2" dump
  check 'OPS-S8: capture the upgraded column inventory' capture_new_columns "$dir"
  check 'OPS-S8: all old tables can omit newly added columns' check_release_columns
  dump="$(find "$dir/backups" -maxdepth 1 -type f -name 'pre-update-*.sql.gz' -print -quit)"
  check 'rollback: the update backed up the 0.9.3 database with its staff authority' \
    update_backup_keeps_staff "$dump"
  if [[ -n "$dump" ]]; then
    cp -p -- "$dump" "$LOGS/original.dump"
    printf 'corrupt' >> "$dump"
    check 'rollback: refuses a changed backup' rollback_refused rollback-corrupt "$dir"
    check 'rollback: installer option 8 reaches the same verifier' rollback_menu_refused "$dir"
    check 'rollback: corruption leaves the upgraded release running' version_is "$dir" "$NEW_VERSION"
    check 'rollback: corruption leaves the new API healthy' wait_http http://127.0.0.1/api/v1/health/
    cp -p -- "$LOGS/original.dump" "$dump"
    rm -- "$LOGS/original.dump"
  else
    check 'rollback: the pre-update backup exists' test -n "$dump"
  fi

  if ! rollback_menu_clean "$dir"; then
    check 'rollback: option 8 restores the clean 0.9.3 database' false
    rollback_refusal_line || echo '      no refusal sentence in the logs'
    local later
    for later in "version marker is $OLD_VERSION" 'old backend and website images are pinned' \
      'restores the old users and their staff grants' 'public API serves through the old website' \
      'all schema definitions match the previous release' 'the old image can insert a record' \
      'the deployment log names both versions and the backup' 'upgrade the restored installation again' \
      'revoke the previously granted staff role' 'post-update revocation refuses rollback' \
      'refusal keeps the upgraded release pinned' 'refusal leaves the current release healthy'; do
      skip_check "rollback: $later" 'option 8 did not roll back'
    done
    return 0
  fi
  check 'rollback: option 8 restores the clean 0.9.3 database' true
  check "rollback: version marker is $OLD_VERSION" version_is "$dir" "$OLD_VERSION"
  check 'rollback: old backend and website images are pinned' old_image_is_pinned "$dir"
  check 'rollback: restores the old users and their staff grants' \
    test "$old_rows" = "$(old_dirs rollback_rows "$dir")"
  check 'rollback: public API serves through the old website' wait_http http://127.0.0.1/api/v1/health/
  old_dirs release_schema "$dir" > "$LOGS/restored-schema.sql"
  check 'rollback: all schema definitions match the previous release' diff -u "$LOGS/old-schema.sql" "$LOGS/restored-schema.sql"
  check 'rollback: the old image can insert a record' old_dirs manage_py "$dir" \
    'from django.contrib.auth import get_user_model as U; U().objects.create(username="after-rollback"); assert U().objects.filter(username="after-rollback").exists()'
  check 'rollback: the deployment log names both versions and the backup' grep -Eq \
    "rollback_complete $NEW_VERSION -> $OLD_VERSION backups/pre-update-.*\.sql\.gz$" "$dir/deployment.log"

  check 'rollback: upgrade the restored 0.9.3 installation again' pipe_install rollback-upgrade "$dir" --non-interactive
  check 'rollback: revoke the previously granted staff role' manage_py "$dir" \
    'from django.contrib.auth import get_user_model as U
from apps.accounts.staff_account_lifecycle import revoke
from apps.makerspaces.models import MakerspaceMembership
row = MakerspaceMembership.staff_tracks.get(user__username="rehearsal-staff")
revoke(U().objects.get(username="admin"), row.makerspace_id, row.pk, reason="Rehearsal revocation")'
  check 'rollback: post-update revocation refuses rollback' rollback_activity_refused "$dir"
  check 'rollback: refusal keeps the upgraded release pinned' version_is "$dir" "$NEW_VERSION"
  check 'rollback: refusal leaves the current release healthy' wait_http http://127.0.0.1/api/v1/health/
}
