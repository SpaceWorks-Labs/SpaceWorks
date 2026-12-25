#!/usr/bin/env bash
# Verified host preflight and dependency admission, sourced by install.sh.
set -euo pipefail
# One command for everyone: --repo (or SPACEWORKS_REPOSITORY) picks a fork up front;
# otherwise a fresh install asks below, defaulting to the main project.
[[ -z "$REPO_ARG" ]] || SPACEWORKS_REPOSITORY="$REPO_ARG"
REPOSITORY="${SPACEWORKS_REPOSITORY:-SpaceWorks-Labs/SpaceWorks}"
INSTALL_DIR="${SPACEWORKS_DIR:-/opt/spaceworks}"
MIN_FREE_KB="${SPACEWORKS_MIN_FREE_KB:-10485760}"  # The same limit and message as standalone-install.sh.
RUN_ROOT=()
SUDO=()
USE_DOCKER_GROUP=0
RUN_INSTALLED_AS_ROOT=0
ACTION=fresh
RELEASE_TAG="v$VERSION"


CREATED_PARENT=0
PLUGIN_STAGE=
say() { printf '[SpaceWorks installer] %s\n' "$*"; }
die() { printf '[SpaceWorks installer] ERROR: %s\n' "$*" >&2; exit 1; }
prompt() {
  local reply
  [[ -r /dev/tty ]] || die "An interactive terminal is required."
  printf '%s' "$1" > /dev/tty
  IFS= read -r reply < /dev/tty || return 1
  printf '%s' "${reply%$'\r'}"
}
cleanup() {
  [[ -z "$PLUGIN_STAGE" ]] || rm -rf -- "$PLUGIN_STAGE"
  [[ -z "${BOOTSTRAP_STAGE:-}" ]] || rm -rf -- "$BOOTSTRAP_STAGE"
  [[ -z "$ARCHIVE" ]] || rm -f -- "$ARCHIVE"
  if [[ "$CREATED_PARENT" == 1 ]]; then
    ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} rmdir -- "$(dirname "$INSTALL_DIR")" 2>/dev/null || true
  fi
}
trap cleanup EXIT
case "$INSTALL_DIR" in
  ""|/|*"'"*|*$'\n'*) die "SPACEWORKS_DIR must be a specific path without single quotes or newlines." ;;
esac
while [[ "$INSTALL_DIR" == */ ]]; do INSTALL_DIR="${INSTALL_DIR%/}"; done
[[ -n "$INSTALL_DIR" ]] || die "SPACEWORKS_DIR cannot be the filesystem root."
[[ "$INSTALL_DIR" == /* ]] || INSTALL_DIR="$PWD/$INSTALL_DIR"
source "$STAGE_DIR/scripts/installer/host-paths.sh"
validate_host_path "$INSTALL_DIR" || die 'The install directory is not canonical or has unsafe ownership.'
say "Preflight only—nothing will be installed until all checks pass."
say "Checking architecture, operating system, dependencies, Docker, release availability, ports, disk space, and existing state."
source "$STAGE_DIR/scripts/installer/host-preflight.sh"
# Hold the folder itself until this process ends. setup.sh takes its own lock only after the copy, and a
# second run must not remove the half-written files of a first one that is still copying them.
INSTALL_FOLDER_FD=''
hold_install_folder() {
  [[ "$HOST_KIND" == linux && -z "$INSTALL_FOLDER_FD" ]] && command -v flock >/dev/null 2>&1 || return 0
  [[ -r "$INSTALL_DIR" ]] || die "$INSTALL_DIR cannot be read. Run the installer as the user who owns that folder."
  exec {INSTALL_FOLDER_FD}< "$INSTALL_DIR"
  flock -n "$INSTALL_FOLDER_FD" || die 'Another install is running in this folder. Wait for it to end.'
}
if [[ -d "$INSTALL_DIR" ]] && ! ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -e "$INSTALL_DIR/."; then
  die "$INSTALL_DIR belongs to another user, so it could not be read. Keep that folder: it may hold the keys of an install. Run this with sudo: curl -fsSL https://github.com/$REPOSITORY/releases/latest/download/install.sh | sudo env SPACEWORKS_DIR='$INSTALL_DIR' SPACEWORKS_REPOSITORY='$REPOSITORY' sh"
fi
if ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -f "$INSTALL_DIR/.spaceworks-version"; then
  if [[ -n "${INSTALL_MENU_CHOICE:-}" ]]; then ACTION="$INSTALL_MENU_CHOICE"
  elif [[ "${SETUP_NON_INTERACTIVE:-0}" == 1 ]]; then ACTION=1; else
  ACTION="$(prompt "
$(print_rerun_menu "$(${RUN_ROOT[@]+"${RUN_ROOT[@]}"} cat "$INSTALL_DIR/.spaceworks-version" 2>/dev/null || true)" "$VERSION")
Choose 1-9 [4]: ")"
  fi
  ACTION="${ACTION:-4}"
  case "$ACTION" in
    1) ACTION=update ;;
    2) ACTION=modules ;;
    3) ACTION=both ;;
    5) ACTION=runner ;;
    6) ACTION=controlplane ;;
    7) ACTION=services ;;
    8) die "Run this to roll back: sudo bash $INSTALL_DIR/scripts/update.sh --rollback. Nothing was changed." ;;
    9) die "Run this to change the web address: sudo bash $INSTALL_DIR/scripts/change-web-address.sh. Nothing was changed." ;;
    4) say "Cancelled; existing deployment was not changed."; exit 130 ;;
    *) die "Invalid menu choice; existing deployment was not changed." ;;
  esac
  ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -f "$INSTALL_DIR/scripts/update.sh" || die "The version marker exists but scripts/update.sh is missing. Repair the install manually."
  if [[ "$(id -u)" != 0 ]] && { [[ ! -w "$INSTALL_DIR" ]] \
    || { [[ "$HOST_KIND" == linux ]] && [[ "$(stat -c %u "$INSTALL_DIR")" == 0 ]]; }; }; then
    command -v sudo >/dev/null 2>&1 || die "The existing install is not writable and sudo is unavailable."
    RUN_ROOT=(sudo)
    RUN_INSTALLED_AS_ROOT=1
  fi
elif ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -e "$INSTALL_DIR"; then
  if ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -d "$INSTALL_DIR" && [[ -z "$(${RUN_ROOT[@]+"${RUN_ROOT[@]}"} find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 ! -name '.spaceworks-install.*.new' -print -quit)" ]]; then
    EMPTY_INSTALL_DIR=1
    # A run stopped while it wrote its very first file leaves only that part file here.
    [[ "${SPACEWORKS_INSTALL_DRY_RUN:-0}" == 1 ]] || ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 -type f -name '.spaceworks-install.*.new' -delete
  else
    root_owned=0; reader=(${RUN_ROOT[@]+"${RUN_ROOT[@]}"})
    if [[ "$HOST_KIND" == linux && "$(id -u)" != 0 && "$(stat -c %u "$INSTALL_DIR")" == 0 ]]; then root_owned=1; reader=(${SUDO[@]+"${SUDO[@]}"}); fi
    if ${reader[@]+"${reader[@]}"} test -f "$INSTALL_DIR/.spaceworks-install.json"; then
      # An install that sudo began is continued with sudo: the command the journal names says so.
      resume_command="$(${reader[@]+"${reader[@]}"} python3 "$STAGE_DIR/scripts/installer/state.py" resume-command --root "$INSTALL_DIR" --repository "$REPOSITORY" --release "$VERSION")" || exit 1
      if [[ -z "$resume_command" ]]; then
        say 'The free profile is prepared in this folder; follow docs/deploy/cloud-free.md.'
        exit 0
      elif [[ "${INSTALL_RESUME:-0}" != 1 || "$root_owned" == 1 ]]; then
        die "$INSTALL_DIR holds an unfinished install. Continue it with: $resume_command"
      fi
      hold_install_folder
      python3 "$STAGE_DIR/scripts/installer/state.py" recover-copy --root "$INSTALL_DIR" --repository "$REPOSITORY" --release "$VERSION" --source "$STAGE_DIR" \
        || die 'The unfinished install was kept as it is; follow the message above.'
      ACTION=resume
    elif ${reader[@]+"${reader[@]}"} test -e "$INSTALL_DIR/.env"; then
      die "$INSTALL_DIR contains state without a completed version marker, and no install journal. Keep that folder: its settings file (.env) holds the keys of its data. Set SPACEWORKS_DIR to another folder for a new install."
    else
      die "$INSTALL_DIR contains state without a completed version marker, and no install journal. It has no settings file. Rename that folder, then run the installer again."
    fi
  fi
else
  EMPTY_INSTALL_DIR=0
fi
# install.sh --dry-run exports SPACEWORKS_INSTALL_DRY_RUN=1: report the plan before any effect.
dry_run_done() {
  say "Dry run plan: $*"
  say "Dry run complete; nothing was installed, written or started."
  exit 0
}
if [[ "${SPACEWORKS_INSTALL_DRY_RUN:-0}" == 1 && "$ACTION" != fresh ]]; then
  dry_run_done "update the install in $INSTALL_DIR to $VERSION (database backup first; modules and data kept)."
fi
if [[ "$ACTION" == runner ]]; then
  ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -f "$INSTALL_DIR/scripts/install-runner.sh" \
    || die 'This installation needs a release update before installing its runner.'
  ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} bash "$INSTALL_DIR/scripts/install-runner.sh"
  exit 0
fi
if [[ "$ACTION" == controlplane ]]; then
  ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -f "$INSTALL_DIR/scripts/control-plane-settings.sh" \
    || die 'This installation needs a release update (option 1) before it can change control-plane access.'
  # RUN_ROOT may only mean "the parent is unwritable"; a user-owned install must run as its owner.
  cp_runner=()
  [[ "$RUN_INSTALLED_AS_ROOT" != 1 ]] || cp_runner=(${RUN_ROOT[@]+"${RUN_ROOT[@]}"})
  ${cp_runner[@]+"${cp_runner[@]}"} bash "$INSTALL_DIR/scripts/control-plane-settings.sh" </dev/tty || exit $?
  exit 0
fi
if [[ "$ACTION" == services ]]; then
  ${RUN_ROOT[@]+"${RUN_ROOT[@]}"} test -f "$INSTALL_DIR/scripts/switch-services.sh"     || die 'This installation needs a release update (option 1) before it can change outside services.'
  sv_runner=()
  [[ "$RUN_INSTALLED_AS_ROOT" != 1 ]] || sv_runner=(${RUN_ROOT[@]+"${RUN_ROOT[@]}"})
  ${sv_runner[@]+"${sv_runner[@]}"} bash "$INSTALL_DIR/scripts/switch-services.sh" menu </dev/tty || exit $?
  exit 0
fi
port_in_use() {
  local port="$1" hex file
  if [[ "$HOST_KIND" == linux ]]; then
    printf -v hex '%04X' "$port"
    for file in /proc/net/tcp /proc/net/tcp6; do
      [[ -r "$file" ]] || continue
      awk -v wanted="$hex" 'NR > 1 { split($2, address, ":"); if (toupper(address[2]) == wanted && $4 == "0A") exit 7 }' "$file" || return 0
    done
    return 1
  fi
  netstat -an 2>/dev/null | awk -v pattern="[:.]${port}[[:space:]]" \
    'toupper($0) ~ /LISTEN/ && $0 ~ pattern { found=1 } END { exit !found }'
}
disk_path="$INSTALL_DIR"
while [[ ! -e "$disk_path" && "$disk_path" != / ]]; do disk_path="$(dirname "$disk_path")"; done
available_kb="$(df -Pk "$disk_path" | awk 'NR == 2 {print $4}')"
[[ "$available_kb" =~ ^[0-9]+$ ]] || die "Could not determine free disk space for $INSTALL_DIR."
((available_kb >= MIN_FREE_KB)) || die "At least $((MIN_FREE_KB / 1048576)) GB of free disk is needed; $disk_path has $((available_kb / 1024)) MB."
say "Disk-space check passed."
say "Using verified release $VERSION ($REPOSITORY)."
if [[ "$ACTION" == fresh ]]; then
  source "$STAGE_DIR/scripts/setup-questions.sh"
  source "$STAGE_DIR/scripts/installer/linux-dependencies.sh"
  SETUP_HOST_PLAN="install $(linux_dependency_packages); enable Docker/access if needed; install $RELEASE_TAG in $INSTALL_DIR; write private settings; pull images; initialize database; create your admin/makerspace; apply selected modules; start selected services; install the optional GitHub Actions runner"
  if [[ "${SPACEWORKS_INSTALL_DRY_RUN:-0}" == 1 && "${SETUP_NON_INTERACTIVE:-0}" == 1 && -z "${ANSWERS_ARG:-}" ]]; then
    dry_run_done "ask the deployment questions, then $SETUP_HOST_PLAN."
  fi
  [[ "${SPACEWORKS_INSTALL_DRY_RUN:-0}" != 1 ]] || say "Dry run: answer the questions to preview the plan; nothing is installed."
  if [[ "${SETUP_NON_INTERACTIVE:-0}" == 1 && "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" != free ]]; then
    ROOT="$STAGE_DIR"
    load_noninteractive_answers "$ANSWERS_ARG" || exit $?
  fi
  ask_setup_questions || exit $?
fi
if [[ "$ACTION" == fresh && "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" == free ]]; then
  # Opt-in free profile: setup writes its private environment only and claims no
  # host ports or services on this server.
  say "Free profile selected; setup will write its private environment and start nothing."
elif [[ "$ACTION" == fresh ]]; then
  persist_setup_answers "$STAGE_DIR/.spaceworks-answers"
  ports=()
  if [[ "$HTTPS_MODE" == 2 ]]; then ports+=(80 443)
  elif [[ "$HTTPS_MODE" == 3 ]]; then ports+=(8080)
  elif [[ "$HTTPS_MODE" == 4 ]]; then :  # Cloudflare Tunnel: outbound only, no host port
  else ports+=(80); fi
  [[ "$STORAGE" != 1 || "$HOSTING_MODEL" == 3 ]] || ports+=(9000 9001)
  if [[ "$HTTPS_MODE" == 2 && -n "${CONTROL_PLANE_TUNNEL_PORT:-}" ]]; then
    for port in "${ports[@]}"; do
      [[ "$port" != "$CONTROL_PLANE_TUNNEL_PORT" ]] || die "TCP port $port is already selected for another service. Choose a different SSH-tunnel port."
    done
    ports+=("$CONTROL_PLANE_TUNNEL_PORT")
  fi
  for port in "${ports[@]}"; do
    port_in_use "$port" && die "TCP port $port is already in use (find the program with: sudo ss -ltnp 'sport = :$port'). Stop it or choose the own-proxy HTTPS option, then rerun; nothing was changed."
  done
  if ((${#ports[@]})); then say "Required TCP ports ${ports[*]} are free."; else say "No inbound TCP port is needed (outbound-only tunnel)."; fi
fi
[[ "${SPACEWORKS_INSTALL_DRY_RUN:-0}" != 1 ]] || dry_run_done "${SETUP_HOST_PLAN:-prepare the selected profile}."
source "$STAGE_DIR/scripts/installer/linux-dependencies.sh"

if ((${#missing[@]} > 0)); then
  confirm_linux_dependencies
  install_linux_dependencies
elif [[ "${INSTALL_RUNNER:-N}" =~ ^[Yy] ]] && ! command -v python3 >/dev/null 2>&1; then
  confirm_linux_dependencies
  install_linux_dependencies
fi
if ! docker compose version >/dev/null 2>&1; then
  PLUGIN_STAGE="$(mktemp -d)"
  python3 "$STAGE_DIR/scripts/installer/compose-plugin.py" "$ARCH" "$PLUGIN_STAGE" || die 'Could not verify Compose.'
  ${SUDO[@]+"${SUDO[@]}"} install -m 0755 -d /usr/local/lib/docker/cli-plugins
  ${SUDO[@]+"${SUDO[@]}"} install -m 0755 "$PLUGIN_STAGE/compose-plugin" "/usr/local/lib/docker/cli-plugins/.docker-compose-$$"
  ${SUDO[@]+"${SUDO[@]}"} mv -f "/usr/local/lib/docker/cli-plugins/.docker-compose-$$" /usr/local/lib/docker/cli-plugins/docker-compose
  rm -rf -- "$PLUGIN_STAGE"
  PLUGIN_STAGE=
fi
if ! docker info >/dev/null 2>&1; then
  if [[ "$HOST_KIND" == linux && -d /run/systemd/system ]] && command -v systemctl >/dev/null 2>&1; then
    ${SUDO[@]+"${SUDO[@]}"} systemctl enable --now docker || die 'Docker service failed to start.'
  fi
fi
if ! docker info >/dev/null 2>&1; then
  if [[ "$HOST_KIND" == linux && "$(id -u)" != 0 && ${#SUDO[@]} -gt 0 ]] && ${SUDO[@]+"${SUDO[@]}"} docker info >/dev/null 2>&1; then
    if [[ "$RUN_INSTALLED_AS_ROOT" == 0 ]]; then
      operator="$(id -un)"
      ${SUDO[@]+"${SUDO[@]}"} usermod -aG docker "$operator" \
        || die "Run sudo usermod -aG docker '$operator' (if the group is missing, run sudo groupadd docker first), sign out and back in, then rerun."
      command -v sg >/dev/null 2>&1 || die "Docker access needs refreshed group membership. Sign out, sign in, and rerun this installer."
      sg docker -c 'docker info >/dev/null 2>&1' || die "Docker is still inaccessible inside the docker group. Sign out and back in, test docker info, and rerun; if needed, configure Docker's socket group before retrying."
      USE_DOCKER_GROUP=1
      say "Added $operator to the docker group; setup will use that group for this run."
    fi
  else
    if [[ "$HOST_KIND" == linux && ! -d /run/systemd/system ]]; then
      die 'Non-systemd Linux requires an already-running Docker daemon. Start Docker using the operating system service manager, verify docker info as the install owner, then retry.'
    fi
    die "Docker is inaccessible. Run sudo systemctl start docker; then test sudo docker info. For user access, run sudo usermod -aG docker \$(id -un), sign out and back in, then rerun."
  fi
fi
docker compose version >/dev/null 2>&1 || die "Docker Compose V2 is still unavailable after dependency setup."
if [[ "$HOST_KIND" == linux && "$ACTION" == fresh ]]; then
  if [[ "$RUN_INSTALLED_AS_ROOT" == 1 ]]; then
    docker_root="$(${RUN_ROOT[@]+"${RUN_ROOT[@]}"} docker info --format '{{.DockerRootDir}}')"
  elif [[ "$USE_DOCKER_GROUP" == 1 ]]; then
    docker_root="$(sg docker -c "docker info --format '{{.DockerRootDir}}'")"
  else
    docker_root="$(docker info --format '{{.DockerRootDir}}')"
  fi
  [[ "$docker_root" == /* ]] || die 'Cannot verify Docker data-root capacity.'
  source "$STAGE_DIR/scripts/installer/capacity.sh"
  require_capacity "$MIN_FREE_KB" "$INSTALL_DIR" "$docker_root" "${SPACEWORKS_OPS_HOST_DIR:-/var/lib/spaceworks/ops}" || die 'Insufficient host capacity.'
fi
# Only now is Docker installed, running and reachable; read the engine as setup will use it.
if [[ "$ACTION" == fresh && "${HTTPS_MODE:-}" == 2 && -n "${CONTROL_PLANE_TUNNEL_PORT:-}" ]]; then
  if [[ "$RUN_INSTALLED_AS_ROOT" == 1 ]]; then
    engine="$(${RUN_ROOT[@]+"${RUN_ROOT[@]}"} docker version --format '{{.Server.Version}}' 2>/dev/null || true)"
  elif [[ "$USE_DOCKER_GROUP" == 1 ]]; then
    engine="$(sg docker -c "docker version --format '{{.Server.Version}}'" 2>/dev/null || true)"
  else
    engine="$(docker version --format '{{.Server.Version}}' 2>/dev/null || true)"
  fi
  source "$STAGE_DIR/scripts/compose-deployment.sh"
  require_tunnel_engine "$engine" || die 'Cannot install the control-plane SSH tunnel with this Docker Engine.'
fi
source "$STAGE_DIR/scripts/installer/install-finish.sh"
