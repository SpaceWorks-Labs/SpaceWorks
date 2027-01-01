#!/usr/bin/env bash
# Apply host proxy settings while keeping the running release and database pointer.
set -euo pipefail

probe() {
  local url="$1" expected="$2" attempt code; shift 2
  for attempt in {1..6}; do
    code="$(curl --silent --show-error --max-time 10 -o "$PROBE_BODY" -w '%{http_code}' "$@" "$url")" || code=failed
    case "$expected:$code" in
      ready:200|missing:404) return 0 ;;
      on:200) if grep -q csrfmiddlewaretoken "$PROBE_BODY"; then return 0; fi ;;
      on:403) if [[ -n "$CONTROL_PLANE_ALLOW_CIDRS" ]]; then say 'allowlist active'; return 0; fi ;;
      off:200) if ! grep -q csrfmiddlewaretoken "$PROBE_BODY"; then return 0; fi ;;
      off:404) return 0 ;;  # #189/#191: the website answers 404 for the control plane
      tunnel:200) if grep -q csrfmiddlewaretoken "$PROBE_BODY"; then return 0; fi ;;
    esac
    [[ "$attempt" == 6 ]] || sleep 5
  done
  die "Probe failed: $url (HTTP $code; expected $expected)."
}

# Callers may source this file for its functions without applying anything.
[[ "${BASH_SOURCE[0]}" == "$0" ]] || return 0
APPLY_SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$APPLY_SCRIPT_DIR/.." && pwd)}"
cd "$ROOT"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT"
export SPACEWORKS_STATIC_ENV_FILE="$ROOT/.env"
source "$APPLY_SCRIPT_DIR/install-owner.sh"
require_install_owner "$APPLY_SCRIPT_DIR/apply-settings.sh" "$@"
say() { printf '[Space Works settings] %s\n' "$*"; }
die() { printf '[Space Works settings] ERROR: %s\n' "$*" >&2; exit 1; }
refuse() { printf '[Space Works settings] ERROR: %s\n' "$*" >&2; exit 64; }
source "$APPLY_SCRIPT_DIR/../frontend/docker/control-plane-allowlist.sh"
NEW_DOMAIN=''; NEW_TLS_EMAIL=''; NEW_LAYER=''; OLD_LAYER=''
CP_MODE=''; NEW_CIDRS=''; NEW_PORT=''; CIDRS_GIVEN=0; PORT_GIVEN=0; LANDING_MODE=''
while [[ $# -gt 0 ]]; do
  case "$1" in
    --landing)
      [[ $# -ge 2 ]] || refuse "Missing value for $1."
      LANDING_MODE="$2"; [[ "$LANDING_MODE" == on || "$LANDING_MODE" == off ]] || refuse '--landing must be on or off.'
      shift 2 ;;
    --domain|--tls-email)
      [[ $# -ge 2 ]] || refuse "Missing value for $1."
      if [[ "$1" == --domain ]]; then NEW_DOMAIN="${2,,}"; [[ -n "$NEW_DOMAIN" ]] || refuse 'Missing value for --domain.'
      else NEW_TLS_EMAIL="$2"; fi
      shift 2 ;;
    --control-plane|--allow-cidrs|--tunnel-port)
      [[ $# -ge 2 ]] || refuse "Missing value for $1."
      case "$1" in
        --control-plane) CP_MODE="$2"; [[ "$CP_MODE" == on || "$CP_MODE" == off ]] || refuse '--control-plane must be on or off.' ;;
        --allow-cidrs) NEW_CIDRS="$2"; CIDRS_GIVEN=1 ;;
        --tunnel-port) NEW_PORT="$2"; PORT_GIVEN=1 ;;
      esac
      shift 2 ;;
    *) refuse "Unknown argument: $1" ;;
  esac
done
[[ -n "$CP_MODE" || ( "$CIDRS_GIVEN" == 0 && "$PORT_GIVEN" == 0 ) ]] || refuse '--allow-cidrs and --tunnel-port require --control-plane.'
[[ -z "$NEW_TLS_EMAIL" || -n "$NEW_DOMAIN" ]] || refuse '--tls-email requires --domain.'
[[ -z "$NEW_TLS_EMAIL" || "$NEW_TLS_EMAIL" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]] || refuse 'Invalid --tls-email.'
[[ "$CP_MODE" != off || "$CIDRS_GIVEN" == 0 ]] || refuse '--allow-cidrs cannot be used with --control-plane off.'
[[ -z "$NEW_CIDRS" ]] || cp_valid_cidr_list "$NEW_CIDRS" || refuse 'Invalid --allow-cidrs.'
[[ -z "$NEW_PORT" ]] || cp_valid_port "$NEW_PORT" || refuse 'Invalid --tunnel-port.'
command -v flock >/dev/null 2>&1 || refuse 'Host flock is required; run this from Linux or WSL2.'
source "$APPLY_SCRIPT_DIR/compose-deployment.sh"
source "$APPLY_SCRIPT_DIR/spaceworks-repository.sh"
# The lock below must be the one update, restore and retention take, so a different ambient path is refused.
source "$APPLY_SCRIPT_DIR/installer/host-paths.sh"
resolve_host_paths || exit $?
LAYER=none
[[ ! -f "$ROOT/.spaceworks-layer" ]] || LAYER="$(tr -d '[:space:]' < "$ROOT/.spaceworks-layer")"
refuse_single_box_layer "$LAYER" || exit $?
[[ "$LAYER" =~ ^(none|tls|saas|build|build-tls|build-saas)$ ]] \
  || refuse 'Unknown layer in .spaceworks-layer: use none, tls or saas, with build, build-tls or build-saas for images built here.'
[[ "$LAYER" != *saas || ( -z "$CP_MODE" && "$(deployment_value CONTROL_PLANE_PROXY)" != true ) ]] \
  || refuse 'A server with subdomains does not offer the control plane on its websites. Set CONTROL_PLANE_PROXY=false.'
changes=()
if [[ -n "$NEW_DOMAIN" ]]; then
  source "$APPLY_SCRIPT_DIR/installer/domain.sh"
  valid_public_domain "$NEW_DOMAIN" || refuse 'Invalid --domain: use a name such as tools.example.org, without https:// or a path.'
  [[ "$LAYER" == none || "$LAYER" == tls ]] && [[ "$(deployment_value SPACEWORKS_HOSTING_MODEL)" != 3 \
    && -z "$(deployment_value SPACEWORKS_TUNNEL)" && "$(deployment_value SPACEWORKS_RUN_FRONTEND)" != no ]] \
    || refuse '--domain works for one server with its own website. See "Change the web address" in docs/self-hosting.md.'
  [[ "$(deployment_value PUBLIC_DOMAIN)" != "$NEW_DOMAIN" ]] || refuse "The web address is already $NEW_DOMAIN. If the last run was cut off, finish it with: bash scripts/apply-settings.sh"
  web_address_changes "$NEW_DOMAIN" "$NEW_TLS_EMAIL"
  if [[ "$NEW_LAYER" == tls ]]; then
    [[ -n "$NEW_TLS_EMAIL$(deployment_value TLS_EMAIL)" ]] || refuse 'Automatic HTTPS needs --tls-email <address> once.'
    names=("$NEW_DOMAIN")
    [[ "$(deployment_value SPACEWORKS_STORAGE)" == external ]] || names+=("files.$NEW_DOMAIN")
    check_domain_dns "${names[@]}" || refuse 'The new name must have an address first, or HTTPS cannot start. Nothing was changed.'
  fi
fi
LOCK_DIR="$ROOT/.spaceworks-update.lock"
source "$APPLY_SCRIPT_DIR/update-lock.sh"
APPLY_STARTED=0; APP_STOPPED=0; ENV_REWRITTEN=0; PROBE_BODY=''; ENV_TEMP=''; ENV_BACKUP=''
rollback_control_plane() {
  ROLLBACK_STEP='restoring .env'
  ENV_TEMP="$(mktemp "$ROOT/.env.control-plane.XXXXXX")" || return
  cp -- "$ENV_BACKUP" "$ENV_TEMP" && mv -f -- "$ENV_TEMP" "$ROOT/.env" || return
  if [[ -n "$OLD_LAYER" ]]; then
    printf '%s\n' "$OLD_LAYER" > "$ROOT/.spaceworks-layer" || return
    export SPACEWORKS_COMPOSE_LAYER="$OLD_LAYER"
  fi
  ENV_TEMP=''
  if [[ "$APPLY_STARTED" == 0 ]]; then
    printf '%s\n' 'The previous .env was restored; nothing else changed.'
    return 0
  fi
  ROLLBACK_STEP='refreshing topology records'
  if ! declare -F refresh_compose_config >/dev/null; then source "$APPLY_SCRIPT_DIR/setup-host-orchestration.sh" || return; fi
  refresh_compose_config || return
  ROLLBACK_STEP='restarting services'
  "$ROOT/scripts/spaceworks-compose.sh" bundled up -d --remove-orphans --pull never --wait --wait-timeout "$(start_wait_seconds)" || return
  printf '%s\n' 'Rolled back to the previous settings.'
}
cleanup() {
  local status=$?
  trap - EXIT
  set +e
  [[ -z "$PROBE_BODY" ]] || rm -f -- "$PROBE_BODY"
  [[ -z "$ENV_TEMP" ]] || rm -f -- "$ENV_TEMP"
  ENV_TEMP=''
  if [[ "$status" != 0 && "$ENV_REWRITTEN" == 1 ]]; then
    if ! rollback_control_plane >&2; then
      printf 'Rollback incomplete (%s failed).\n' "$ROLLBACK_STEP" >&2
      printf 'The previous settings are kept at %s.\n' "${ENV_BACKUP#"$ROOT"/}" >&2
      printf 'To restore them from the install directory, run: cp -p -- %q .env\n' "${ENV_BACKUP#"$ROOT"/}" >&2
      [[ -z "$OLD_LAYER" ]] || printf 'Also run: echo %s > .spaceworks-layer\n' "$OLD_LAYER" >&2
      printf '%s\n' 'Then run: bash scripts/apply-settings.sh' >&2
    fi
  elif [[ "$status" != 0 && "$APPLY_STARTED" == 1 ]]; then
    printf '%s\n' 'Applying failed. Restore the .env you had before editing (the docs suggest keeping `.env.before-control-plane`), then rerun bash scripts/apply-settings.sh. The database was not touched.' >&2
  fi
  [[ -z "$ENV_TEMP" ]] || rm -f -- "$ENV_TEMP"
  release_update_lock
  exit "$status"
}
trap cleanup EXIT
acquire_update_lock
refuse_unfinished_update
check_only_stored_keys "$ROOT/.env"
[[ "${SPACEWORKS_SERVICE_SWITCH:-0}" == 1 || ! -f "$ROOT/.env.before-services" ]] || cmp -s -- "$ROOT/.env.before-services" "$ROOT/.env" \
  || refuse "A service switch did not finish, so .env names a service nobody tested. To put the previous settings back, run: bash $(printf %q "$ROOT/scripts/switch-services.sh") undo. To keep the new ones, remove .env.before-services."
if [[ -n "$CP_MODE" || -n "$LANDING_MODE" || -n "$NEW_DOMAIN" ]]; then
  backup_env before
  prune_env_backups
  # Decision 300: --landing rewrites only HUB_LANDING_ENABLED; --control-plane only the CONTROL_PLANE_* keys.
  # Decision 2118: --domain rewrites the settings that hold the web address (installer/domain.sh).
  if [[ -n "$LANDING_MODE" ]]; then
    landing=true; [[ "$LANDING_MODE" == on ]] || landing=false
    changes+=("HUB_LANDING_ENABLED=$landing")
  fi
  if [[ -n "$CP_MODE" ]]; then
    proxy=false; [[ "$CP_MODE" != on ]] || proxy=true
    changes+=("CONTROL_PLANE_PROXY=$proxy")
    if [[ -n "$NEW_CIDRS" ]]; then changes+=("CONTROL_PLANE_ALLOW_CIDRS=$NEW_CIDRS"); else changes+=(-CONTROL_PLANE_ALLOW_CIDRS); fi
    if [[ -n "$NEW_PORT" ]]; then changes+=("CONTROL_PLANE_TUNNEL_PORT=$NEW_PORT"); else changes+=(-CONTROL_PLANE_TUNNEL_PORT); fi
  fi
  # The layer first: a run that is cut off in between can then simply be started again. The other order left
  # HTTPS settings without the HTTPS layer, and the second run was refused with "already" (r2 F5).
  ENV_REWRITTEN=1
  if [[ -n "$NEW_LAYER" && "$NEW_LAYER" != "$LAYER" ]]; then
    OLD_LAYER="$LAYER"; LAYER="$NEW_LAYER"
    printf '%s\n' "$LAYER" > "$ROOT/.spaceworks-layer"
  fi
  env_file_update "$ROOT/.env" "${changes[@]}" || die 'The settings were not changed.'
  chmod 600 "$ROOT/.env"
fi
export SPACEWORKS_COMPOSE_LAYER="$LAYER"
unset SPACEWORKS_COMPOSE_BUILD_LAYER
CONTROL_PLANE_PROXY="$(deployment_value CONTROL_PLANE_PROXY)"
CONTROL_PLANE_ALLOW_CIDRS="$(deployment_value CONTROL_PLANE_ALLOW_CIDRS)"
CONTROL_PLANE_TUNNEL_PORT="$(deployment_value CONTROL_PLANE_TUNNEL_PORT)"
export CONTROL_PLANE_PROXY CONTROL_PLANE_ALLOW_CIDRS CONTROL_PLANE_TUNNEL_PORT
case "$CONTROL_PLANE_PROXY" in true|false|'') ;; *) refuse 'CONTROL_PLANE_PROXY must be true or false.' ;; esac
[[ -z "$CONTROL_PLANE_ALLOW_CIDRS" ]] || cp_valid_cidr_list "$CONTROL_PLANE_ALLOW_CIDRS" || refuse 'Invalid CONTROL_PLANE_ALLOW_CIDRS.'
[[ -z "$CONTROL_PLANE_TUNNEL_PORT" ]] || cp_valid_port "$CONTROL_PLANE_TUNNEL_PORT" || refuse 'Invalid CONTROL_PLANE_TUNNEL_PORT.'
# refresh_compose_config records the TLS topologies on every install, so check them before any
# record is rewritten: a refusal halfway through would leave records out of step with .env.
control_plane_settings_valid tls || exit 64
frontend="$(deployment_value SPACEWORKS_RUN_FRONTEND)"
[[ "$CONTROL_PLANE_PROXY" != true || "$frontend" != no || "$LAYER" == *tls ]] || refuse 'API-only control-plane access needs the tls layer; api-edge has no control-plane route.'
if [[ "$LAYER" == *tls && -n "$CONTROL_PLANE_TUNNEL_PORT" ]]; then require_tunnel_engine || exit 64; fi
command -v curl >/dev/null 2>&1 || refuse 'curl is required to verify the applied settings.'
deployment_services
running_container() {
  local containers
  local filters=(--filter "label=com.docker.compose.project.working_dir=$ROOT"
    --filter "label=com.docker.compose.service=$1" --filter label=com.docker.compose.oneoff=False)
  [[ -z "$PROJECT" ]] || filters+=(--filter "label=com.docker.compose.project=$PROJECT")
  containers="$(docker ps "${@:2}" "${filters[@]}" --format '{{.ID}}')"
  [[ "$containers" != *$'\n'* ]] || refuse "Multiple running containers found for $1."
  printf '%s' "$containers"
}
# Settings can be applied while the app is stopped: the installed release is then the recorded one.
installed_release_tag() {
  local tag
  [[ -f "$ROOT/.spaceworks-version" ]] && tag="$(tr -d '[:space:]' < "$ROOT/.spaceworks-version")" \
    && [[ "$tag" =~ ^[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}$ ]] || return
  printf '%s' "$tag"
}

PROJECT='' tag=''
container="$(running_container "$APP_SERVICE")"
if [[ -z "$container" ]]; then
  # A stopped app is started again with the new settings, on the release that is recorded as installed.
  APP_STOPPED=1
  container="$(running_container "$APP_SERVICE" -a)"
  # Images built on this server have no release record; the stopped container names its image.
  tag="$(installed_release_tag)" || { [[ -n "$container" ]] && tag="$(docker inspect --format '{{.Config.Image}}' "$container")" \
    && tag="${tag##*/}" && [[ "$tag" == *:* && "$tag" != *@* ]] && tag="${tag##*:}"; } \
    || refuse "The $APP_SERVICE service must be running, because this server has no record of its installed release."
fi
if [[ -n "$container" ]]; then
  PROJECT="$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$container")"
  [[ -n "$PROJECT" ]] || refuse 'The application has no Compose project label.'
  export COMPOSE_PROJECT_NAME="$PROJECT"
fi
configure_release_repository
alias_renamed_release_images "$tag"
declare -A references identities families
for service in "${IMAGE_SERVICES[@]}"; do
  container="$(running_container "$service")"
  [[ -n "$container" ]] || continue
  read -r reference identity <<< "$(docker inspect --format '{{.Config.Image}} {{.Image}}' "$container")"
  references[$service]="$reference"; identities[$service]="$identity"
  case "$service" in api-edge|clamav) continue ;; esac
  last="${reference##*/}"
  [[ "$reference" != *@* && "$last" == *:* && -n "${last##*:}" ]] || refuse "Service $service needs a tagged image, not a digest reference."
  current_tag="${last##*:}"; family="${reference%:*}"
  [[ -z "$tag" || "$tag" == "$current_tag" ]] || refuse "Service $service has a different release tag."
  tag="$current_tag"
  case "$service" in frontend) key=MAKERSPACE_FRONTEND_IMAGE ;; *) key=MAKERSPACE_BACKEND_IMAGE ;; esac
  [[ -z "${families[$key]:-}" || "${families[$key]}" == "$family" ]] || refuse "Service $service has a different image family."
  families[$key]="$family"; export "$key=$family"
done
export MAKERSPACE_IMAGE_TAG="$tag"
for service in "${!references[@]}"; do
  case "$service" in
    api-edge) constructed=nginx:1.30.9-alpine ;;
    clamav) constructed=clamav/clamav:1.5.5-debian13-slim ;;
    frontend) constructed="$MAKERSPACE_FRONTEND_IMAGE:$tag" ;;
    *) constructed="$MAKERSPACE_BACKEND_IMAGE:$tag" ;;
  esac
  [[ "$constructed" == "${references[$service]}" ]] || refuse "Image reference changed for $service."
  local_id="$(docker image inspect -f '{{.Id}}' "$constructed")" || refuse "Local image missing for $service."
  [[ "$local_id" == "${identities[$service]}" ]] || refuse "Local image tag was repointed for $service."
done
HOST_CONFIG_IMAGE="${identities[backend]:-}"
if [[ -z "$HOST_CONFIG_IMAGE" ]]; then
  HOST_CONFIG_IMAGE="$(docker image inspect -f '{{.Id}}' "$MAKERSPACE_BACKEND_IMAGE:$tag")" || refuse 'The matching backend image must be available locally for host configuration.'
fi
[[ "$APP_STOPPED" == 0 ]] || refuse_unfinished_recovery "$HOST_CONFIG_IMAGE"
OPS_HOST_DIR="$OPS_DIR"
export HOST_CONFIG_IMAGE
if [[ -z "$ENV_BACKUP" ]]; then
  backup_env applied
  prune_env_backups
fi
APPLY_STARTED=1
source "$APPLY_SCRIPT_DIR/setup-host-orchestration.sh"
refresh_compose_config
[[ "$APP_STOPPED" == 0 ]] || say "The app was stopped. Starting release $tag with the new settings."
"$ROOT/scripts/spaceworks-compose.sh" bundled up -d --remove-orphans --pull never --wait --wait-timeout "$(start_wait_seconds)"
for service in "${!identities[@]}"; do
  container="$(running_container "$service")"
  [[ -n "$container" && "$(docker inspect --format '{{.Image}}' "$container")" == "${identities[$service]}" ]] || die "Running image changed for $service."
done
PROBE_BODY="$(mktemp "$ROOT/backups/.settings-probe.XXXXXX")"
mapfile -t target < <(control_plane_probe_target)
probe "${target[0]}/api/v1/health/readiness/" ready "${target[@]:1}"
expected=off
if [[ "$CONTROL_PLANE_PROXY" == true ]]; then expected=on
elif [[ "$frontend" == no ]]; then expected=missing; fi
probe "${target[0]}/control/login/" "$expected" "${target[@]:1}"
if [[ "$LAYER" == *tls && -n "$CONTROL_PLANE_TUNNEL_PORT" ]]; then
  probe "https://localhost:$CONTROL_PLANE_TUNNEL_PORT/control/login/" tunnel -k
fi
if [[ "$CONTROL_PLANE_PROXY" == true ]]; then say "Control plane: $(deployment_value PUBLIC_APP_BASE_URL)/control/"
else say "Control plane: off (see docs/self-hosting.md, 'Reaching the control plane')"; fi
if [[ "$LAYER" == *tls && -n "$CONTROL_PLANE_TUNNEL_PORT" ]]; then
  say "SSH tunnel: ssh -L 8443:127.0.0.1:$CONTROL_PLANE_TUNNEL_PORT <you>@<this server>, then https://localhost:8443/control/"
fi
if [[ -n "$NEW_DOMAIN" ]]; then
  say "Web address: https://$NEW_DOMAIN"
  if [[ "$LAYER" == tls ]]; then
    say 'Opening the new address the way a browser does. This can take a minute.'
    check_public_https "${names[@]}"
  else
    source "$APPLY_SCRIPT_DIR/setup-proxy-config.sh"
    WEBHOST="$NEW_DOMAIN"; STORAGE=1; [[ "$(deployment_value SPACEWORKS_STORAGE)" != external ]] || STORAGE=2
    if write_proxy_nginx_config; then say 'Your own proxy must forward the new name too: see spaceworks-proxy.nginx.conf.'
    else say 'spaceworks-proxy.nginx.conf could not be written. Your own proxy must forward the new name too.'; fi
  fi
fi
