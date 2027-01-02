#!/usr/bin/env bash
# Use the running installation only to validate data; execute the selected tooling.
handoff_release_bundle() {
  [[ "${SPACEWORKS_SELECTED_BUNDLE_VERSION:-}" != "$version" || "$UPDATE_SCRIPT_DIR" == "$ROOT/scripts" ]] || return 0
  command -v tar >/dev/null 2>&1 || die "tar is required to install the selected host bundle."
  command -v python3 >/dev/null 2>&1 || die 'Verified updates require Python 3.10+; use the current install.sh bootstrap to prepare it.'
  BUNDLE_STAGE="$(mktemp -d "$ROOT/.spaceworks-update.XXXXXX")"
  python3 -I "$UPDATE_SCRIPT_DIR/installer/release-fetch.py" --repository "$SPACEWORKS_REPOSITORY" \
    --version "$version" --destination "$BUNDLE_STAGE" >/dev/null \
    || die 'Could not verify the complete selected release bundle. Nothing was changed; check the internet connection and run the same command again.'
  local stage="$BUNDLE_STAGE/runtime" status
  # Validate the complete runtime manifest before executing any downloaded code.
  validate_host_bundle "$stage"
  say "Continuing with host tooling from $SPACEWORKS_REPOSITORY v$version."
  release_update_lock
  if command -v flock >/dev/null 2>&1; then flock -u 8; exec 8>&-; fi
  status=0
  local arguments=(${UPDATE_ARGUMENTS[@]+"${UPDATE_ARGUMENTS[@]}"})
  [[ -n "$REQUESTED_VERSION" ]] || arguments+=(--version "$version")
  pass_given_keys
  SPACEWORKS_SELECTED_BUNDLE_VERSION="$version" SPACEWORKS_REPOSITORY="$SPACEWORKS_REPOSITORY" \
    bash "$stage/scripts/update.sh" "${arguments[@]}" || status=$?
  exit "$status"
}

update_recovery_ready() {
  [[ "$(uname -s)" == Linux ]] || return 0
  python3 -I "$UPDATE_SCRIPT_DIR/installer/recovery-toolchain.py" verify "$(pwd -P)" "$version" \
    "$SPACEWORKS_REPOSITORY" "$MAKERSPACE_BACKEND_IMAGE" "$MAKERSPACE_FRONTEND_IMAGE"
}

provision_update_recovery() {
  [[ "$(uname -s)" == Linux ]] || return 0
  local stage root digest tool
  root="$(pwd -P)" || return
  stage="$(cd "$1" && pwd -P)" || return
  tool="$stage/runtime/scripts/installer/recovery-toolchain.py"
  digest="$(python3 -I - "$stage/runtime/.spaceworks-release.json" "$SPACEWORKS_REPOSITORY" "$version" <<'PY'
import json, re, sys
from pathlib import Path
path, repository, release = sys.argv[1:]
metadata = json.loads(Path(path).read_text(encoding="utf-8"))
digest = metadata["archive_sha256"]
if (metadata["repository"], metadata["release"]) != (repository, release) or not re.fullmatch(r"[0-9a-f]{64}", digest):
    sys.exit(1)
print(digest)
PY
  )" || return
  local args=("$root" "$version" "$stage/release.tar.gz" "$digest" "$SPACEWORKS_REPOSITORY"
    "$MAKERSPACE_BACKEND_IMAGE" "$MAKERSPACE_FRONTEND_IMAGE")
  if (( EUID == 0 )); then
    python3 -I - install "${args[@]}" < "$tool" || return
  else
    # The Actions runner already has rootful Docker access. Use the same verified
    # installer with only the deployment (read-only) and recovery parent mounted.
    python3 -I "$tool" verify-parent "$root" || return
    docker run --rm -i --pull never --network none --read-only --user 0:0 --entrypoint python \
      -v "$root:$root:ro" -v /usr/local/lib:/recovery-host-lib "$MAKERSPACE_BACKEND_IMAGE:$version" \
      -I - install-mounted "${args[@]}" < "$tool" || return
  fi
  update_recovery_ready
}

# Upgrades are forward-only (decision 219g): no flag, --force included, selects an older or
# same-run release. Rollback restores the database and its matching host bundle.
FORWARD_ONLY_HINT='Upgrades are forward-only: scripts/update.sh --rollback can restore the previous release if the database activity check passes (docs/install-and-update.md#rolling-back).'

refuse_release_downgrade() {
  [[ -n "$current" ]] || return 0
  local current_run selected_run index comparison
  local current_base=() selected_base=()
  [[ "$current" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.([0-9]+)\.[0-9a-f]{12}$ ]] \
    || die 'Installed version is unrecognized; refusing an unproven upgrade.'
  current_run="${BASH_REMATCH[1]}"
  [[ "$version" =~ -main\.([0-9]+)\. ]] || die 'Invalid selected release.'
  selected_run="${BASH_REMATCH[1]}"
  IFS=. read -ra current_base <<< "${current%%-main.*}"
  IFS=. read -ra selected_base <<< "${version%%-main.*}"
  for index in 0 1 2; do
    comparison="$(compare_release_decimal "${selected_base[index]}" "${current_base[index]}")"
    [[ "$comparison" != -1 ]] || die "Refusing release downgrade: $current -> $version. $FORWARD_ONLY_HINT"
    # A strictly higher X.Y.Z is an upgrade whatever the run counter says (a reset workflow counter must not block it).
    [[ "$comparison" == 0 ]] || return 0
  done
  [[ "$(compare_release_decimal "$selected_run" "$current_run")" == 1 ]] \
    || die "Refusing release downgrade or conflicting run: $current -> $version. $FORWARD_ONLY_HINT"
}

compare_release_decimal() {
  local selected_run="$1" current_run="$2"
  # Decimal string comparison avoids overflow and octal interpretation.
  current_run="$(printf '%s' "$current_run" | sed 's/^0*//')"; current_run="${current_run:-0}"
  selected_run="$(printf '%s' "$selected_run" | sed 's/^0*//')"; selected_run="${selected_run:-0}"
  if [[ "$selected_run" == "$current_run" ]]; then
    echo 0
  elif (( ${#selected_run} < ${#current_run} )) || \
    { (( ${#selected_run} == ${#current_run} )) && [[ "$selected_run" < "$current_run" ]]; }; then
    echo -1
  else
    echo 1
  fi
}
