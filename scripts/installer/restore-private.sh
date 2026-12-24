#!/usr/bin/env bash
# The two dumps pg_restore reads as the database superuser live here, in a directory only root
# can open: uid 10001 owns ops/work and could swap a dump there after the app had checked it.
RESTORE_PRIVATE="$OPS_DIR/restore-$RESTORE_ID"
PRE_DB="$RESTORE_PRIVATE/pre-restore.dump"
ARCHIVE_DB="$RESTORE_PRIVATE/database.dump"

prepare_restore_private() {
  [[ ! -L "$RESTORE_PRIVATE" && ( ! -e "$RESTORE_PRIVATE" || ( -d "$RESTORE_PRIVATE" && -O "$RESTORE_PRIVATE" ) ) ]] || return 1
  ( umask 077; mkdir -p -- "$RESTORE_PRIVATE" ) && chmod 700 "$RESTORE_PRIVATE"
}

# Hold standard input beside the snapshot's name; publish it only after the dump itself succeeded.
hold_restore_snapshot() { rm -f -- "$PRE_DB.new" && ( umask 077; cat > "$PRE_DB.new" ); }
publish_restore_snapshot() { sync -f -- "$PRE_DB.new" && mv -fT -- "$PRE_DB.new" "$PRE_DB"; }

# Copy the archive's database dump out of the app's workspace once, and accept only the exact
# bytes the archive signature names. The app checked them too, but its files stay its own.
secure_archive_database() {
  local archive_id="$1" image="$2" key expected digest size
  [[ "$image" =~ ^sha256:[0-9a-f]{64}$ ]] || return 1
  rm -f -- "$ARCHIVE_DB" "$RESTORE_PRIVATE/manifest.json" || return
  ( umask 077; work_path read "restore-$RESTORE_ID/bundle/manifest.json" > "$RESTORE_PRIVATE/manifest.json" ) || return
  key="$(deployment_value BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY)" || return
  expected="$(BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY="$key" docker run --rm -i --user 0:0 --network none --read-only \
    -e BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY --entrypoint python "$image" -c \
    "$(cat "$RESTORE_SCRIPT_DIR/installer/verify-archive-dump.py")" "$archive_id" < "$RESTORE_PRIVATE/manifest.json")" || return
  read -r digest size <<< "${expected//$'\r'/}"
  [[ "$digest" =~ ^[0-9a-f]{64}$ && "$size" =~ ^[1-9][0-9]*$ ]] || return 1
  work_path copy "restore-$RESTORE_ID/bundle/database.dump" "$ARCHIVE_DB" "$digest" "$size"
}

remove_restore_private() { rm -rf -- "$RESTORE_PRIVATE"; }
