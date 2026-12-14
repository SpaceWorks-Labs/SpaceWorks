#!/usr/bin/env bash
# Capture with the pinned image and prove the database name/OID/UUID as its owner.
rollback_state_run() {
  local action="$1" database="$2" database_oid="$3" database_uuid="$4" input="${5:-}"
  local tools="${ROLLBACK_TOOLS:-$UPDATE_SCRIPT_DIR/installer}" mounts=() url='' mode=direct user='' password=''
  local no_pathconv="${MSYS_NO_PATHCONV:-}"
  if [[ "$(deployment_value SPACEWORKS_DATABASE)" == external ]]; then
    url="$(deployment_value SPACEWORKS_MAINTENANCE_DATABASE_URL | sed 's/\\\(.\)/\1/g')"
    mode="$(deployment_value DATABASE_MAINTENANCE_CONNECTION_MODE)"
    [[ -n "$url" && "${mode:-direct}" =~ ^(direct|session)$ ]] || return 1
  else
    user="$(deployment_value POSTGRES_USER)"
    password="$(deployment_value POSTGRES_PASSWORD | sed 's/\\\(.\)/\1/g')"
    [[ -n "$password" ]] || return 1
  fi
  if command -v cygpath >/dev/null 2>&1; then
    tools="$(cygpath -m "$tools")" || return
    [[ -z "$input" ]] || input="$(cygpath -m "$input")" || return
    no_pathconv=1
  fi
  if [[ "$action" == backup ]]; then
    mounts=(-v "$input:/rollback-backup")
  elif [[ -n "$input" ]]; then
    mounts=(-v "$input:/rollback-input.json:ro")
  fi
  SW_ROLLBACK_OWNER_URL="$url" SW_ROLLBACK_OWNER_USER="${user:-makerspace}" SW_ROLLBACK_OWNER_PASSWORD="$password" \
    DATABASE_CONNECTION_MODE="${mode:-direct}" MSYS_NO_PATHCONV="$no_pathconv" \
    "${COMPOSE[@]}" run --rm --no-deps -T --user 0:0 --entrypoint python \
    -e SW_ROLLBACK_OWNER_URL -e SW_ROLLBACK_OWNER_USER -e SW_ROLLBACK_OWNER_PASSWORD -e DATABASE_CONNECTION_MODE \
    -v "$tools:/rollback-state:ro" "${mounts[@]}" "$APP_SERVICE" \
    /rollback-state/rollback-state.py "$action" "$database" "$database_oid" "$database_uuid" "$backup_name"
}

create_rollback_snapshot() {
  local temporary dump target="$ROOT/backups/$backup_name"
  [[ ! -e "$target" && ! -L "$target" && ! -e "$target.state.json" && ! -L "$target.state.json" ]] || return 1
  temporary="$(mktemp "$ROOT/backups/.rollback-state.XXXXXX")" || return
  dump="$(mktemp "$ROOT/backups/.rollback-backup.XXXXXX")" || { rm -f -- "$temporary"; return 1; }
  if ! rollback_state_run backup "$@" "$dump" > "$temporary" || [[ ! -s "$temporary" || ! -s "$dump" ]] \
    || ! mv -fT -- "$temporary" "$target.state.json" || ! mv -fT -- "$dump" "$target"; then
    rm -f -- "$temporary" "$dump"
    return 1
  fi
}

rollback_report_path() {
  printf '%s/backups/before-rollback-%s.loss.json\n' "$ROOT" "${backup_name%%.*}"
}

describe_rollback_report() {
  python3 -I - "$1" "$2" "$backup_name" <<'PY'
from collections import defaultdict
import json
from pathlib import Path
import sys

path, mode, backup = sys.argv[1:]
with Path(path).open(encoding="utf-8") as source:
    report = json.load(source)
assert (report["schema"], report["backup"]) == (1, backup)
if mode == "money":
    sys.exit(10 if report["reconciliation"] else 0)
for field, heading in (("authority", "Access and permission changes"),
                       ("reconciliation", "Open money reconciliation items")):
    groups = defaultdict(list)
    for item in report[field]:
        key = (item["before"] or item["after"])["id"] if field == "authority" else item["id"]
        groups[item["table"]].append(str(key))
    if groups:
        print(f"{heading}:")
    for table, ids in sorted(groups.items()):
        print(f"  {table} ({len(ids)}): {', '.join(ids)}")
sys.exit(10 if report["authority"] or report["reconciliation"] else 0)
PY
}

check_rollback_loss() {
  local mode="$1" report temporary status=0
  report="$(rollback_report_path)"
  [[ ! -L "$report" ]] || die 'The post-update loss report is redirected.'
  temporary="$(mktemp "$ROOT/backups/.rollback-loss.XXXXXX")" || die 'Cannot create the private rollback report.'
  if ! rollback_state_run compare "$name" "$oid" "$uuid" "$ROOT/backups/$backup_name.state.json" > "$temporary"; then
    rm -f -- "$temporary"
    die 'rollback_state_unverified: Cannot check post-update changes.'
  fi
  describe_rollback_report "$temporary" groups || status=$?
  if [[ "$status" == 10 && "$ACCEPT_POST_UPDATE_LOSS" != 1 ]]; then
    rm -f -- "$temporary"
    printf '%s\n' 'rollback_post_update_loss: Review the rows above and pass --accept-post-update-loss to proceed.' >&2
    exit 65
  fi
  if [[ "$status" != 0 && "$status" != 10 ]]; then
    rm -f -- "$temporary"
    die 'rollback_state_unverified: Cannot read the report of post-update changes.'
  fi
  if [[ "$mode" == preserve ]]; then
    mv -fT -- "$temporary" "$report" || die 'Cannot preserve the report of post-update changes.'
    say "Kept the post-update report at backups/${report##*/}."
  else
    rm -f -- "$temporary"
  fi
}
