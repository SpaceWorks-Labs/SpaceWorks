#!/usr/bin/env bash
# Load-bearing Compose launcher: static config first, atomic DB pointer last.
set -euo pipefail

WRAPPER_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$WRAPPER_SCRIPT_DIR/.." && pwd)}"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT"
source "$WRAPPER_SCRIPT_DIR/spaceworks-repository.sh"
source "$WRAPPER_SCRIPT_DIR/compose-deployment.sh"
if [[ -n "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" ]]; then
  [[ "$SPACEWORKS_RECOVERY_CODE_ROOT/scripts" == "$WRAPPER_SCRIPT_DIR" ]] || exit 64
fi
# In memory only: this script checks the settings file, so it must never write it.
configure_release_repository
TOPOLOGY="${1:-}"
[[ "$TOPOLOGY" == "bundled" || "$TOPOLOGY" == "cloud" ]] || {
  echo "usage: scripts/spaceworks-compose.sh <bundled|cloud> [compose arguments...]" >&2
  exit 64
}
shift

# A curl install writes the exact release only after setup succeeds. Keep every
# later Compose invocation on that reproducible tag unless the operator/update
# process explicitly supplies a different one in the shell.
if [[ -z "${MAKERSPACE_IMAGE_TAG:-}" && -f "$ROOT/.spaceworks-version" ]] \
  && [[ -z "$(repository_env_value MAKERSPACE_IMAGE_TAG)" ]]; then
  pinned_tag="$(tr -d '[:space:]' < "$ROOT/.spaceworks-version")"
  [[ "$pinned_tag" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || {
    echo "Invalid image tag in $ROOT/.spaceworks-version." >&2
    exit 64
  }
  export MAKERSPACE_IMAGE_TAG="$pinned_tag"
fi

# Compose has its own global -f flag. Only these subcommands use -f locally.
local_short_flag=
case "${1:-}" in logs) local_short_flag=--follow ;; rm) local_short_flag=--force ;; esac
forwarded=()
for argument in "$@"; do
  if [[ "$argument" == -f && -n "$local_short_flag" ]]; then argument="$local_short_flag"; fi
  case "$argument" in
    -f|--file|--file=*|-f*|--env-file|--env-file=*|--project-directory|--project-directory=*)
      echo "Compose file, env-file and project-directory overrides are forbidden by the committed wrapper." >&2
      exit 64
      ;;
  esac
  forwarded+=("$argument")
done
set -- ${forwarded[@]+"${forwarded[@]}"}

compose_root="${SPACEWORKS_RECOVERY_CODE_ROOT:-$ROOT}"
if [[ "$TOPOLOGY" == "bundled" ]]; then
  STATIC_ENV="${SPACEWORKS_STATIC_ENV_FILE:-$ROOT/.env}"
  COMPOSE_FILES=("$compose_root/docker-compose.prod.yml")
else
  STATIC_ENV="${SPACEWORKS_STATIC_ENV_FILE:-/etc/spaceworks/cloud.env}"
  COMPOSE_FILES=("$ROOT/docker-compose.cloud.yml")
fi
if [[ -n "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" ]]; then
  # Compose and its digest verifier must read the same private copy throughout recovery.
  recovery_env="$(mktemp -d /run/spaceworks-recovery-env.XXXXXX)"
  trap 'rm -f -- "$recovery_env/.env"; rmdir -- "$recovery_env"' EXIT
  python3 -I - "$ROOT" "$STATIC_ENV" "$recovery_env/.env" <<'PY'
import os
import shutil
import stat
import sys

root, original, snapshot = sys.argv[1:]
with os.fdopen(os.open(original, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
    info = os.fstat(source.fileno())
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077
            or info.st_uid not in {0, os.stat(root).st_uid}):
        sys.exit("Compose environment must be a private regular deployment file.")
    with open(snapshot, "xb") as target:
        os.fchmod(target.fileno(), 0o600)
        shutil.copyfileobj(source, target)
PY
  STATIC_ENV="$recovery_env/.env"
fi
# These commands make containers from the settings, so a value that only the shell has is refused. Every other one
# (logs, ps, stop, exec) starts nothing with it and goes on; Compose never sees the value.
if [[ "$TOPOLOGY" == bundled ]]; then
  option=''
  for argument in "$@"; do
    [[ -z "$option" ]] || { option=''; continue; }
    case "$argument" in
      --profile|--progress|--parallel|--ansi|-p|--project-name) option=1 ;;
      -*) ;;
      up|run|create|scale|watch) check_file_only_names "$STATIC_ENV" || exit 64; break ;;
      *) break ;;
    esac
  done
fi
source "$WRAPPER_SCRIPT_DIR/installer/host-paths.sh"
resolve_host_paths || exit $?
POINTER="$OPS_DIR/database-pointer.env"
RECORD="$OPS_DIR/compose-topology.json"
LAYER="${SPACEWORKS_COMPOSE_LAYER:-}"
# The Compose layer chosen at setup persists here across updates.
if [[ -z "$LAYER" && -f "$ROOT/.spaceworks-layer" ]]; then
  LAYER="$(tr -d '[:space:]' < "$ROOT/.spaceworks-layer")"
  [[ "$LAYER" =~ ^[a-z-]+$ ]] || { echo "Invalid layer in $ROOT/.spaceworks-layer." >&2; exit 64; }
fi
LAYER="${LAYER:-none}"
if [[ "${SPACEWORKS_COMPOSE_BUILD_LAYER:-0}" == 1 ]]; then
  case "$LAYER" in
    none) LAYER=build ;;
    tls|saas) LAYER="build-$LAYER" ;;
  esac
fi
refuse_single_box_layer "$LAYER" || exit $?
if [[ "$TOPOLOGY" == "cloud" && "$LAYER" != "none" ]]; then
  echo "Named Compose overlays are available only for bundled topology." >&2
  exit 64
fi
case "$LAYER" in
  none) ;;
  build) COMPOSE_FILES+=("$compose_root/docker/compose.build.yml") ;;
  tls) COMPOSE_FILES+=("$compose_root/docker/compose.tls.yml") ;;
  build-tls)
    COMPOSE_FILES+=("$compose_root/docker/compose.build.yml" "$compose_root/docker/compose.tls.yml")
    ;;
  saas) COMPOSE_FILES+=("$compose_root/docker/compose.saas.yml") ;;
  build-saas)
    COMPOSE_FILES+=("$compose_root/docker/compose.build.yml" "$compose_root/docker/compose.saas.yml")
    ;;
  *)
    echo "Unknown Compose layer; use none, build, tls, build-tls, saas, build-saas." >&2
    exit 64
    ;;
esac
if [[ -n "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" && "$LAYER" == build* ]]; then
  echo 'Protected recovery requires the pinned release images.' >&2
  exit 64
fi
if [[ "$LAYER" != "none" ]]; then
  RECORD="$OPS_DIR/compose-topology-$LAYER.json"
fi
if [[ "$TOPOLOGY" == bundled ]]; then
  saved_profiles="$(deployment_value COMPOSE_PROFILES)"
  if [[ -n "$saved_profiles" ]]; then
    [[ "$saved_profiles" =~ ^[a-zA-Z0-9_-]+(,[a-zA-Z0-9_-]+)*$ ]] || { echo 'Invalid saved Compose profiles.' >&2; exit 64; }
    export COMPOSE_PROFILES="$saved_profiles${COMPOSE_PROFILES:+,$COMPOSE_PROFILES}"
  fi
  append_deployment_layers "$LAYER" "$compose_root"
  if [[ "$DEPLOYMENT_SUFFIX" == *-control-tunnel* ]]; then
    require_tunnel_engine || exit 64
  fi
  RECORD="${RECORD%.json}${DEPLOYMENT_SUFFIX}.json"
  if [[ "$LAYER" == *tls ]]; then
    export COMPOSE_PROFILES="tls${COMPOSE_PROFILES:+,$COMPOSE_PROFILES}"
  fi
fi

# The check names a command to run; inside its container the install folder has another name.
export SPACEWORKS_SHOWN_INSTALL_DIR="$ROOT"
VALIDATE=(python3 "$WRAPPER_SCRIPT_DIR/validate-compose-wrapper.py"
  --topology "$TOPOLOGY" --static-env "$STATIC_ENV"
  --pointer "$POINTER" --record "$RECORD")
COMPOSE_ARGS=(--env-file "$STATIC_ENV" --env-file "$POINTER")
[[ "$compose_root" == "$ROOT" ]] || COMPOSE_ARGS+=(--project-directory "$ROOT")
for file in ${COMPOSE_FILES[@]+"${COMPOSE_FILES[@]}"}; do
  VALIDATE+=(--compose-file "$file")
  COMPOSE_ARGS+=(-f "$file")
done
if [[ -f "$WRAPPER_SCRIPT_DIR/../backend/manage.py" ]] && command -v python3 >/dev/null 2>&1 \
  && python3 -c 'import sys; raise SystemExit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
  ${VALIDATE[@]+"${VALIDATE[@]}"}
else
  # Release bundles get the validator's backend code from the image. Validate
  # as the host UID and retain supplementary read groups for private records.
  # A file bind mount would hide a symlink from the validator's lstat check.
  if [[ ! -f "$STATIC_ENV" || -L "$STATIC_ENV" ]]; then
    echo 'Compose static environment must be a regular file.' >&2
    exit 64
  fi
  image_tag="${MAKERSPACE_IMAGE_TAG:-$(deployment_value MAKERSPACE_IMAGE_TAG)}"
  image="${HOST_CONFIG_IMAGE:-$MAKERSPACE_BACKEND_IMAGE:${image_tag:-latest}}"
  groups=()
  for gid in $(id -G); do groups+=(--group-add "$gid"); done
  container_args=(--topology "$TOPOLOGY" --static-env /static.env
    --pointer /ops/database-pointer.env --record "/ops/$(basename "$RECORD")")
  validation_root=/repo
  [[ "$compose_root" == "$ROOT" ]] || validation_root=/validation-code
  for file in ${COMPOSE_FILES[@]+"${COMPOSE_FILES[@]}"}; do
    container_args+=(--compose-file "$validation_root/${file#"$compose_root/"}")
  done
  MSYS_NO_PATHCONV=1 docker run --rm --network none --read-only \
    --user "$(id -u):$(id -g)" ${groups[@]+"${groups[@]}"} --entrypoint python \
    -e SPACEWORKS_UPDATE_INSTALL_DIR=/repo -e SPACEWORKS_SHOWN_INSTALL_DIR \
    -v "$ROOT:/repo:ro" -v "$STATIC_ENV:/static.env:ro" -v "$OPS_DIR:/ops:ro" \
    -v "$WRAPPER_SCRIPT_DIR/..:/validation-code:ro" \
    "$image" /validation-code/scripts/validate-compose-wrapper.py ${container_args[@]+"${container_args[@]}"}
fi

# Shell values outrank every --env-file during interpolation. Remove both pointer
# names before Docker Compose starts so only the final pointer file can define them.
unset DATABASE_URL
unset SPACEWORKS_DB_POINTER_GENERATION
# The control-plane selectors and the ports they are checked against were validated from .env
# above; a shell export would otherwise reach Compose unvalidated (e.g. a Caddy import glob).
unset CONTROL_PLANE_PROXY CONTROL_PLANE_ALLOW_CIDRS CONTROL_PLANE_TUNNEL_PORT
unset TLS_HTTP_PORT TLS_HTTPS_PORT MINIO_API_PORT MINIO_CONSOLE_PORT
# The tunnel token and selector were validated from .env; a shell export must not replace them.
unset CLOUDFLARE_TUNNEL_TOKEN SPACEWORKS_TUNNEL
# The settings file is the only source of a key. In the cloud topology an operator's secret store may fill the shell.
[[ "$TOPOLOGY" != bundled ]] || unset "${SAVED_KEY_NAMES[@]}" "${FILE_ONLY_NAMES[@]}"
if [[ -n "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" ]]; then
  docker compose "${COMPOSE_ARGS[@]}" "$@"
  exit $?
fi
exec docker compose ${COMPOSE_ARGS[@]+"${COMPOSE_ARGS[@]}"} "$@"
