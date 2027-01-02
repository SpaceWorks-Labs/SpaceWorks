#!/usr/bin/env bash
# Portable updater lock. Uses host flock when available and a crash-recoverable
# PID/timestamp directory lock for Git Bash hosts where flock is unavailable.
source "$(dirname "${BASH_SOURCE[0]}")/installer/setup-lock.sh"

acquire_update_lock() {
  local now owner_pid="" owner_started="" age="unknown"
  if [[ "$(uname -s)" == Linux ]] && ! command -v flock >/dev/null 2>&1; then
    die 'Linux updates require flock from util-linux before any host changes.'
  fi
  now="$(date +%s)"
  if ! mkdir "$LOCK_DIR" 2>/dev/null; then
    if [[ -f "$LOCK_DIR/owner" ]]; then
      read -r owner_pid owner_started < "$LOCK_DIR/owner" || true
    elif [[ -f "$LOCK_DIR/pid" ]]; then
      owner_pid="$(tr -dc '0-9' < "$LOCK_DIR/pid")"
    fi
    if [[ "$owner_started" =~ ^[0-9]+$ && "$now" -ge "$owner_started" ]]; then
      age="$((now - owner_started))s"
    fi
    if [[ "$owner_pid" =~ ^[0-9]+$ ]] && lock_owner_alive "$owner_pid" "$owner_started"; then
      if [[ "${UPDATE_LOCK_OVERRIDE:-0}" != 1 ]]; then
        die "Another update owns $LOCK_DIR (PID $owner_pid, age $age). If that PID is unrelated or wedged, verify it first, then rerun with --override-lock."
      fi
      say "Overriding the update lock owned by live PID $owner_pid (age $age) at operator request."
    elif [[ "$owner_pid" =~ ^[0-9]+$ ]]; then
      say "Recovering the stale update lock left by ended PID $owner_pid (age $age)."
    elif [[ "${UPDATE_LOCK_OVERRIDE:-0}" == 1 ]]; then
      say "Overriding an unreadable update lock at operator request."
    else
      die "The existing update lock has no readable owner. Inspect $LOCK_DIR, then rerun with --override-lock if no update is active."
    fi
    rm -f -- "$LOCK_DIR/owner" "$LOCK_DIR/pid"
    rmdir "$LOCK_DIR" 2>/dev/null || die "Could not clear $LOCK_DIR; it contains unexpected files."
    mkdir "$LOCK_DIR"
  fi
  printf '%s %s\n' "$$" "$now" > "$LOCK_DIR/owner"
  UPDATE_LOCK_HELD=1
  clear_settings_leftovers "$ROOT"

  # Pre-H1 has no shared authority directory yet. Its transition verifies the
  # old release/DB and makes the backup before provisioning that root-owned lock.
  if [[ "${SPACEWORKS_LEGACY_LOCK_ONLY:-0}" == 1 && ! -f "$OPS_DIR/operation.lock" ]]; then
    return 0
  fi
  mkdir -p "$OPS_DIR" || die "Cannot access $OPS_DIR. Run bash $(printf %q "$ROOT/scripts/init-host-orchestration.sh") as the install owner, then rerun the update."
  if command -v flock >/dev/null 2>&1; then
    [[ ! -e "$OPS_DIR/operation.lock" || -w "$OPS_DIR/operation.lock" ]] \
      || die "The host operation lock is not writable. Run bash $(printf %q "$ROOT/scripts/init-host-orchestration.sh") as the install owner, then retry."
    exec 8>"$OPS_DIR/operation.lock"
    flock -n 8 || die "Another backup, restore, verification, or update is running."
    SPACEWORKS_OPERATION_LOCK_HELD=1
    clear_update_leftovers
  else
    say "Host flock is unavailable; using the PID/timestamp update lock. Dead owners are recovered automatically; use --override-lock only after verifying no update is active."
  fi
}

release_update_lock() {
  local owner_pid=""
  [[ "${UPDATE_LOCK_HELD:-0}" == 1 ]] || return 0
  if [[ -f "$LOCK_DIR/owner" ]]; then
    read -r owner_pid _ < "$LOCK_DIR/owner" || true
  fi
  if [[ "$owner_pid" == "$$" ]]; then
    rm -f -- "$LOCK_DIR/owner"
    rmdir "$LOCK_DIR" 2>/dev/null || true
  fi
  UPDATE_LOCK_HELD=0
}
