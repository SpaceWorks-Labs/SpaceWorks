#!/usr/bin/env bash
# Sourced by host entry points. The directory owner also owns setup and cron.
require_install_owner() {
  # Every script that people start comes through here: it works on the settings of ROOT, whatever the shell exports.
  export SPACEWORKS_STATIC_ENV_FILE="$ROOT/.env"
  (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4) )) || {
    echo 'SpaceWorks requires Bash 4.4+.' >&2; exit 64;
  }
  if ! python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1 \
    && python -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
    SPACEWORKS_INSTALL_PYTHON="$(command -v python)"; export SPACEWORKS_INSTALL_PYTHON
    python3() { "$SPACEWORKS_INSTALL_PYTHON" "$@"; }
    export -f python3
  fi
  local entrypoint="$1"; shift
  local owner current name key
  local forwarded=()
  [[ "$(uname -s)" == Linux ]] || return 0
  owner="$(stat -c %u "$ROOT")"
  current="$(id -u)"
  [[ "$owner" != "$current" ]] || return 0
  if [[ "$owner" == 0 ]]; then
    command -v sudo >/dev/null 2>&1 || {
      printf 'ERROR: %s is root-owned. Run sudo bash %q' "$ROOT" "$entrypoint" >&2
      printf ' %q' "$@" >&2; printf '\n' >&2
      exit 1
    }
    # Preserve only the host configuration knobs, never the ambient DB pointer.
    for key in SPACEWORKS_OPS_HOST_DIR SPACEWORKS_HOST_STATE_DIR \
      SPACEWORKS_COMPOSE_LAYER SPACEWORKS_COMPOSE_BUILD_LAYER \
      SPACEWORKS_UPDATE_INSTALL_DIR \
      SPACEWORKS_ACCEPT_CHANGES SPACEWORKS_REPOSITORY SPACEWORKS_INSTALL_REPOSITORY_PINNED SPACEWORKS_RUNNER_DIR \
      MAKERSPACE_IMAGE_TAG MAKERSPACE_BACKEND_IMAGE MAKERSPACE_FRONTEND_IMAGE; do
      if [[ -n "${!key:-}" ]]; then forwarded+=("$key=${!key}"); fi
    done
    printf 'Root-owned install: continuing as root using sudo.\n'
    source "$(dirname "${BASH_SOURCE[0]}")/installer/environment-continuity.sh"
    preserve_installer_environment
    local preserve_args=()
    [[ -z "$INSTALLER_PRESERVED_NAMES" ]] || preserve_args+=("--preserve-env=$INSTALLER_PRESERVED_NAMES")
    exec sudo "${preserve_args[@]}" env ${forwarded[@]+"${forwarded[@]}"} bash "$entrypoint" "$@"
  fi
  name="$(stat -c %U "$ROOT")"
  printf 'ERROR: %s belongs to %s (UID %s). Sign in as that user and run bash %q' \
    "$ROOT" "$name" "$owner" "$entrypoint" >&2
  printf ' %q' "$@" >&2; printf '\n' >&2
  exit 1
}
