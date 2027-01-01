#!/usr/bin/env bash
# Capture with the pinned image and prove the database name/OID/UUID as its owner.
rollback_state_run() {
  local action="$1" database="$2" database_oid="$3" database_uuid="$4" input="${5:-}"
  local tools="${ROLLBACK_TOOLS:-$UPDATE_SCRIPT_DIR/installer}" mounts=() url='' mode=direct user='' password=''
  local no_pathconv="${MSYS_NO_PATHCONV:-}"
  if [[ "$(deployment_value SPACEWORKS_DATABASE)" == external ]]; then
    url="$(deployment_value SPACEWORKS_MAINTENANCE_DATABASE_URL)"
    mode="$(deployment_value DATABASE_MAINTENANCE_CONNECTION_MODE)"
    [[ -n "$url" && "${mode:-direct}" =~ ^(direct|session)$ ]] || return 1
  else
    user="$(deployment_value POSTGRES_USER)"
    password="$(deployment_value POSTGRES_PASSWORD)"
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

# The one line rollback-state.py writes when it refuses: "writes|table,table" or "unclassified|table".
rollback_refusal_detail() {
  tr -d '\r' | grep -E '^(writes|unclassified)\|[A-Za-z0-9_.$,]*$' | tail -n 1
}

post_update_activity() {
  local kind="${1%%|*}" names="${1#*|}" where=''
  [[ "$1" == *'|'* && -n "$names" ]] || names=''
  names="${names//,/, }"
  if [[ "$kind" == unclassified ]]; then
    printf 'rollback_unclassified_tables: This release does not know these tables and cannot guard them: %s. Nothing was written to them. Roll forward with a fixed release instead.\n' "$names" >&2
    return 65
  fi
  [[ -z "$names" ]] || where=" (tables: $names)"
  printf 'rollback_post_update_activity: Post-update activity exists%s. Roll forward with a fixed release instead.\n' "$where" >&2
  return 65
}

check_rollback_activity() {
  case "$proof" in
    dirty) post_update_activity "${detail:-}" ;;
    checkpoint) rollback_state_run compare "$name" "$oid" "$uuid" "$ROOT/.spaceworks-rollback.json" ;;
    *) printf '%s\n' 'rollback_state_unverified: No verified migration checkpoint.' >&2; return 1 ;;
  esac
}

check_update_backup_before_migration() {
  # Old writers can commit between the dump and the stop. Such an update can
  # proceed, but will never get a checkpoint that would hide those writes.
  local output
  UPDATE_ROLLBACK_ACTIVITY=0
  UPDATE_ROLLBACK_DETAIL=''
  output="$(rollback_state_run compare-backup "$@" "$ROOT/backups/$backup_name.state.json")" || {
    UPDATE_ROLLBACK_ACTIVITY=1
    UPDATE_ROLLBACK_DETAIL="$(rollback_refusal_detail <<< "$output")" || UPDATE_ROLLBACK_DETAIL=''
  }
}

checkpoint_migrated_release() {
  local rollback_image="$MAKERSPACE_BACKEND_IMAGE:$version" temporary status=0
  if [[ "$UPDATE_ROLLBACK_ACTIVITY" == 0 ]]; then
    temporary="$(mktemp "$ROOT/backups/.rollback-checkpoint.XXXXXX")" || return
    rollback_state_run arm "$@" > "$temporary" || status=$?
    if [[ "$status" == 0 ]]; then
      rollback_record checkpoint < "$temporary" || status=$?
      rm -f -- "$temporary"
      return "$status"
    fi
    UPDATE_ROLLBACK_DETAIL="$(rollback_refusal_detail < "$temporary")" || UPDATE_ROLLBACK_DETAIL=''
    rm -f -- "$temporary"
  fi
  rollback_record activity ${UPDATE_ROLLBACK_DETAIL:+"$UPDATE_ROLLBACK_DETAIL"} || return
  warn 'Rollback is unavailable for this update. Roll forward with a fixed release if needed.'
}
