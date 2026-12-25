#!/usr/bin/env bash
# A lock from before the last start of the server belongs to nobody, even when its number is in use again.
# LOCK_OWNER_ALIVE PID STARTED; without a readable time only the number counts.
lock_is_from_before_start() {
  local name started
  [[ "$1" =~ ^[0-9]+$ && -r /proc/stat ]] || return 1
  while read -r name started _; do
    [[ "$name" != btime ]] || { [[ "$started" =~ ^[0-9]+$ ]] && ((10#$1 < started)); return; }
  done < /proc/stat
  return 1
}

# kill -0 also fails for a live process of another user, so only "no such process" means dead.
lock_owner_alive() {
  local message
  ! lock_is_from_before_start "${2:-}" || return 1
  message="$(LC_ALL=C kill -0 "$1" 2>&1)" && return 0
  [[ "$message" == *'not permitted'* || -d "/proc/$1" ]]
}

# Our scripts end a temporary name with six random characters from mktemp, or 16 hexadecimal ones from
# root-files.py. A word ("backup", "Before") or a number ("251225") there was given by a person and stays.
has_random_end() {
  local end="${1##*.}"
  [[ "$end" =~ ^[0-9a-f]{16}$ ]] \
    || [[ "$end" =~ ^[[:alnum:]]{6}$ && ! "$end" =~ ^([[:alpha:]][[:lower:]]+|[[:upper:]]+|[0-9]+)$ ]]
}

# A run that was killed while it saved the settings leaves its private copy of them. Only the holder of
# the lock may write settings, so any such copy it finds is a leftover.
clear_settings_leftovers() {
  local copy mode
  for copy in "$ROOT"/.env.{new,building,control-plane}.?????? "$ROOT"/.env.new.???????????????? \
    "$ROOT/.env.before-services.new"; do
    [[ -f "$copy" && ! -L "$copy" ]] || continue
    [[ "$copy" == *.before-services.new ]] || has_random_end "$copy" || continue
    # Ours are private; Windows has no such mode.
    mode="$(stat -c %a -- "$copy" 2>/dev/null)" || continue
    [[ "$mode" == *0 || "$(uname -s)" != Linux ]] || continue
    rm -f -- "$copy" 2>/dev/null || true
  done
}

# A killed update or rollback also leaves its downloaded release, half-copied files (one can be a copy of the
# settings) and unfinished database dumps. For the holder of both locks only. Two downloads stay: the one this
# process runs from, and the one an unfinished rollback goes on with.
clear_update_leftovers() {
  local stage active='' own="${UPDATE_SCRIPT_DIR:-/}"
  local copies='.*/\.deploy-\(bundle\|recover\|release\|rollback\|version\|journal\)\.......'
  [[ ! -f "$ROOT/.spaceworks-rollback-active" ]] || active="$(cat "$ROOT/.spaceworks-rollback-active")" || return 0
  for stage in "$ROOT"/.spaceworks-update.??????; do
    [[ -d "$stage" && ! -L "$stage" && "${stage##*/}" != "$active" ]] && has_random_end "$stage" || continue
    [[ ! "$own/.." -ef "$stage" && ! "$own/../.." -ef "$stage" ]] || continue
    rm -rf -- "$stage" 2>/dev/null || true
  done
  while IFS= read -r stage; do
    ! has_random_end "$stage" || rm -f -- "$stage" 2>/dev/null || true
  done < <(
    find "$ROOT/backups" -maxdepth 1 -type f -regex '.*/\.rollback-\(dump\|state\|backup\|checkpoint\)\.......' 2>/dev/null
    find "$ROOT" -maxdepth 1 -type f -regex "$copies" 2>/dev/null
    find "$ROOT"/{deploy,docker,frontend,scripts} -maxdepth 2 -type f -regex "$copies" 2>/dev/null)
}

# Use the updater's portable exclusion, then the shared host lock when it exists.
acquire_setup_lock() {
  SETUP_LOCK_DIR="$ROOT/.spaceworks-update.lock"
  local owner='' started=''
  if ! mkdir -m 700 "$SETUP_LOCK_DIR" 2>/dev/null; then
    [[ -d "$SETUP_LOCK_DIR" && ! -L "$SETUP_LOCK_DIR" ]] || return 1
    [[ -f "$SETUP_LOCK_DIR/owner" && ! -L "$SETUP_LOCK_DIR/owner" ]] || return 1
    read -r owner started < "$SETUP_LOCK_DIR/owner" || return 1
    [[ "$owner" =~ ^[0-9]+$ ]] || return 1
    ! lock_owner_alive "$owner" "$started" || return 1
    rm -f -- "$SETUP_LOCK_DIR/owner" || return
    rmdir "$SETUP_LOCK_DIR" || return
    mkdir -m 700 "$SETUP_LOCK_DIR" || return
  fi
  printf '%s %s\n' "$$" "$(date +%s)" > "$SETUP_LOCK_DIR/owner" || return
  clear_settings_leftovers
}

lock_setup_operation() {
  [[ "${SPACEWORKS_OPERATION_LOCK_HELD:-0}" != 1 ]] || return 0
  if command -v flock >/dev/null 2>&1; then
    [[ ! -L "$OPS_HOST_DIR/operation.lock" ]] || return 1
    exec 9>"$OPS_HOST_DIR/operation.lock"
    flock -n 9 || return
    SPACEWORKS_OPERATION_LOCK_HELD=1
  elif [[ "$(uname -s)" == Linux ]]; then
    echo 'Linux setup requires flock before host-state changes.' >&2; return 64
  fi
}

release_setup_lock() {
  local owner=''
  if [[ -f "${SETUP_LOCK_DIR:-}/owner" ]]; then
    read -r owner _ < "$SETUP_LOCK_DIR/owner" || true
    if [[ "$owner" == "$$" ]]; then
      rm -f -- "$SETUP_LOCK_DIR/owner"
      rmdir -- "$SETUP_LOCK_DIR"
    fi
  fi
}
