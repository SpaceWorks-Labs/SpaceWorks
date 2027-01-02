#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/installer/env-file.sh"

# Read only named configuration values; never execute the private .env as shell code.
repository_env_value() { env_file_value "$1" "${SPACEWORKS_STATIC_ENV_FILE:-$ROOT/.env}"; }

# Owner decision #107: the GitHub org SpaceWorks-HQ was renamed SpaceWorks-Labs and its
# images moved to ghcr.io/spaceworks-labs. Print the renamed value for an old official
# name, or nothing. Forks and every other owner are left untouched.
renamed_release_value() {
  local key="$1" value="$2" lower
  lower="$(printf '%s' "$value" | tr '[:upper:]' '[:lower:]')"
  case "$key" in
    SPACEWORKS_REPOSITORY)
      [[ "$lower" == spaceworks-hq/* ]] && printf 'SpaceWorks-Labs/%s' "${value#*/}" ;;
    MAKERSPACE_BACKEND_IMAGE|MAKERSPACE_FRONTEND_IMAGE)
      [[ "$lower" == ghcr.io/spaceworks-hq/* ]] && printf 'ghcr.io/spaceworks-labs/%s' "${value#ghcr.io/*/}" ;;
  esac
  return 0
}

# Save the new names in the settings file (one atomic rename that keeps owner and mode) and log each
# change. The file is checked against a recorded digest before every Compose call, so this is only for a
# step that makes the new record right after it (refresh_compose_config, and update.sh before that call).
migrate_renamed_release_owner() {
  local file="${SPACEWORKS_STATIC_ENV_FILE:-$ROOT/.env}" key saved renamed changes=()
  for key in SPACEWORKS_REPOSITORY MAKERSPACE_BACKEND_IMAGE MAKERSPACE_FRONTEND_IMAGE; do
    saved="$(repository_env_value "$key")" || return
    renamed="$(renamed_release_value "$key" "$saved")"
    [[ -n "$renamed" ]] || continue
    changes+=("$key=$renamed")
    printf 'NOTICE: %s changed from %s to %s in %s (GitHub org SpaceWorks-HQ is now SpaceWorks-Labs).\n' \
      "$key" "$saved" "$renamed" "$file" >&2
  done
  ((${#changes[@]} == 0)) || env_file_update "$file" "${changes[@]}"
}

# The images of the release that is already here still carry the old name on this server. Give them the
# new one as well, so that nothing depends on downloading that old release again.
alias_renamed_release_images() {
  local tag="$1" key new old
  [[ -n "$tag" ]] || return 0
  for key in MAKERSPACE_BACKEND_IMAGE MAKERSPACE_FRONTEND_IMAGE; do
    new="${!key}"; old="ghcr.io/spaceworks-hq/${new#ghcr.io/spaceworks-labs/}"
    [[ "$new" == ghcr.io/spaceworks-labs/* ]] || continue
    docker image inspect "$new:$tag" >/dev/null 2>&1 && continue
    docker image inspect "$old:$tag" >/dev/null 2>&1 || continue
    docker tag "$old:$tag" "$new:$tag" || return
  done
}

# Resolve and export the release names. The old organisation name becomes the new one in memory only;
# the settings file is never written here.
configure_release_repository() {
  local owner key value renamed
  for key in SPACEWORKS_REPOSITORY MAKERSPACE_BACKEND_IMAGE MAKERSPACE_FRONTEND_IMAGE; do
    value="${!key:-}"
    [[ -n "$value" ]] || value="$(repository_env_value "$key")" || return
    renamed="$(renamed_release_value "$key" "$value")"
    [[ -n "$renamed" ]] || continue
    [[ -z "${!key:-}" ]] || printf 'NOTICE: %s %s is now %s (GitHub org SpaceWorks-HQ is now SpaceWorks-Labs).\n' \
      "$key" "$value" "$renamed" >&2
    printf -v "$key" '%s' "$renamed"
  done
  SPACEWORKS_REPOSITORY="${SPACEWORKS_REPOSITORY:-$(repository_env_value SPACEWORKS_REPOSITORY)}"
  SPACEWORKS_REPOSITORY="${SPACEWORKS_REPOSITORY:-SpaceWorks-Labs/SpaceWorks}"
  [[ "$SPACEWORKS_REPOSITORY" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}$ ]] \
    && [[ "$SPACEWORKS_REPOSITORY" != */. && "$SPACEWORKS_REPOSITORY" != */.. ]] || {
    printf 'ERROR: SPACEWORKS_REPOSITORY must be a GitHub owner/repo name.\n' >&2
    return 1
  }
  owner="$(printf '%s' "${SPACEWORKS_REPOSITORY%%/*}" | tr '[:upper:]' '[:lower:]')"
  for key in MAKERSPACE_BACKEND_IMAGE MAKERSPACE_FRONTEND_IMAGE; do
    value="${!key:-$(repository_env_value "$key")}"
    if [[ -z "$value" ]]; then
      case "$key" in
        MAKERSPACE_BACKEND_IMAGE) value="ghcr.io/$owner/spaceworks-backend" ;;
        MAKERSPACE_FRONTEND_IMAGE) value="ghcr.io/$owner/spaceworks-frontend" ;;
      esac
    fi
    export "$key=$value"
  done
  export SPACEWORKS_REPOSITORY
}
