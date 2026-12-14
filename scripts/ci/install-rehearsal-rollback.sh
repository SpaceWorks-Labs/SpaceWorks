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

before, after = map(inventory, sys.argv[1:])
assert ('public', 'accounts_user', 'id') in before and ('public', 'accounts_user', 'id') in after
old_tables = {key[:2] for key in before}
missing = sorted('.'.join(key) for key in after.keys() - before.keys() if key[:2] in old_tables and after[key])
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

rollback_loss_refused() {
  local dir="$1" status=0
  bash "$dir/scripts/update.sh" --rollback > "$LOGS/rollback-loss.log" 2>&1 || status=$?
  [[ "$status" == 65 ]] && grep -q '^rollback_post_update_loss:' "$LOGS/rollback-loss.log" \
    && grep -q '^Access and permission changes:' "$LOGS/rollback-loss.log"
}

rollback_menu_accepts_loss() {
  local dir="$1"
  printf '8\ny\nACCEPT POST-UPDATE LOSS\n' > "$LOGS/rollback-menu-accept-input"
  SPACEWORKS_INSTALL_TEST_MODE=1 SPACEWORKS_INSTALL_TEST_TTY="$LOGS/rollback-menu-accept-input" \
    pipe_install rollback-menu-accept "$dir"
}

rollback_revocation_kept() {
  python3 -c 'import json, sys
before, after = map(json.loads, sys.argv[1:])
assert before["users"] == after["users"]
assert len(before["grants"]) == len(after["grants"]) == 1
assert before["grants"][0][-1] == "active"
assert after["grants"][0] == before["grants"][0][:-1] + ["revoked"]' "$1" "$2"
}

capture_new_columns() { release_columns "$1" > "$LOGS/new-columns.txt"; }

legacy_rollback_snapshot_keeps_staff() {
  local dump="$1"
  python3 - "$dump" <<'PY'
import json
from pathlib import Path
import sys

dump = Path(sys.argv[1])
with dump.open("rb") as archive:
    assert archive.read(5) == b"PGDMP"
report = json.loads(dump.with_name(dump.name + ".state.json").read_text())
authority = report["authority"]
users = authority["accounts_user"]
memberships = authority["makerspaces_makerspacemembership"].values()
staff_managers = [row for row in memberships if row["role"] == "space_manager" and row["status"] == "active"
                  and str(row["user_id"]) in users]
assert len(staff_managers) >= 2
assert "payments_payment" in report["money"]
PY
}

rollback_scenario() {  # Runs after the same 0.9.3 install and upgrade used by upgrade_scenario.
  local dir="$1" old_rows="$2" dump
  check 'OPS-S8: capture the upgraded column inventory' capture_new_columns "$dir"
  check 'OPS-S8: all old tables can omit newly added columns' check_release_columns
  check 'rollback: write an account after the update' manage_py "$dir" \
    'from django.contrib.auth import get_user_model as U; U().objects.create(username="after-upgrade")'

  dump="$(find "$dir/backups" -maxdepth 1 -type f -name 'pre-h1-*.dump' -print -quit)"
  check 'rollback: selected-release tooling took a legacy dump and captured existing staff authority' \
    legacy_rollback_snapshot_keeps_staff "$dump"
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
    check 'rollback: pre-H1 backup exists' test -n "$dump"
  fi

  check 'rollback: revoke the previously granted staff role' manage_py "$dir" \
    'from django.contrib.auth import get_user_model as U
from apps.accounts.staff_account_lifecycle import revoke
from apps.makerspaces.models import MakerspaceMembership
row = MakerspaceMembership.staff_tracks.get(user__username="rehearsal-staff")
revoke(U().objects.get(username="admin"), row.makerspace_id, row.pk, reason="Rehearsal revocation")'
  check 'rollback: post-update revocation requires explicit acceptance' rollback_loss_refused "$dir"
  check 'rollback: refusal leaves the current release healthy' wait_http http://127.0.0.1/api/v1/health/
  check 'rollback: option 8 restores after the typed acknowledgement' rollback_menu_accepts_loss "$dir"
  check "rollback: version marker is $OLD_VERSION" version_is "$dir" "$OLD_VERSION"
  check 'rollback: old backend and website images are pinned' old_image_is_pinned "$dir"
  check 'rollback: restores old users and keeps the post-update revocation' \
    rollback_revocation_kept "$old_rows" "$(old_dirs rollback_rows "$dir")"
  check 'rollback: public API serves through the old website' wait_http http://127.0.0.1/api/v1/health/
  old_dirs release_schema "$dir" > "$LOGS/restored-schema.sql"
  check 'rollback: all schema definitions match the previous release' diff -u "$LOGS/old-schema.sql" "$LOGS/restored-schema.sql"
  check 'rollback: the old image can insert a record' old_dirs manage_py "$dir" \
    'from django.contrib.auth import get_user_model as U; U().objects.create(username="after-rollback"); assert U().objects.filter(username="after-rollback").exists()'
  check 'rollback: the deployment log names both versions and the backup' grep -Eq \
    "rollback_complete $NEW_VERSION -> $OLD_VERSION backups/pre-h1-.*\.dump$" "$dir/deployment.log"
}
