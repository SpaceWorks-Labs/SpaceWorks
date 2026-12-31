#!/usr/bin/env bash
# Space Works - guided first-run setup (Linux, or Windows through WSL2).
# Run it from the project folder:  bash setup.sh
set +x
set -euo pipefail
cd "$(dirname "$0")"
[[ "$(uname -s)" != Darwin ]] || { echo 'macOS cannot run a SpaceWorks server. Use a Linux server, or Windows through WSL2 (Ubuntu): https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/install-and-update.md' >&2; exit 64; }

ROOT="$PWD"
case "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" in
  full|free) ;;
  *) echo 'Use the full (default) or free deployment profile.' >&2; exit 64 ;;
esac
source "$ROOT/scripts/compose-deployment.sh"
if [[ -f "$ROOT/.spaceworks-layer" ]]; then
  refuse_single_box_layer "$(tr -d '[:space:]' < "$ROOT/.spaceworks-layer")" || exit $?
fi
source "$ROOT/scripts/install-owner.sh"
require_install_owner "$ROOT/setup.sh" "$@"
COMPOSE=("$ROOT/scripts/spaceworks-compose.sh" bundled)
BUILD_FROM_SOURCE=0
SETUP_NON_INTERACTIVE=0
ANSWERS_ARG=''
while (($#)); do
  case "$1" in
    --build) BUILD_FROM_SOURCE=1 ;;
    --non-interactive) SETUP_NON_INTERACTIVE=1 ;;
    --answers-file) (($# > 1)) || exit 64; ANSWERS_ARG="$2"; shift ;;
    --resume) [[ -f .spaceworks-install.json ]] || { echo 'No private incomplete-install journal.' >&2; exit 64; } ;;
    --profile) (($# > 1)) || exit 64; SPACEWORKS_DEPLOYMENT_PROFILE="$2"; shift ;;
    --profile=*) SPACEWORKS_DEPLOYMENT_PROFILE="${1#*=}" ;;
    --frontend) (($# > 1)) || exit 64; SPACEWORKS_FRONTEND="$2"; shift ;;
    --frontend=*) SPACEWORKS_FRONTEND="${1#*=}" ;;
    *) printf 'Usage: bash setup.sh [--build] [--resume] [--profile full|free] [--frontend full|api-only] [--non-interactive --answers-file private.json]\n' >&2; exit 64 ;;
  esac
  shift
done
case "${SPACEWORKS_FRONTEND:-}" in
  ''|full|api-only) ;;
  *) echo 'Use --frontend full (web app + API) or --frontend api-only.' >&2; exit 64 ;;
esac
# The frontend mode is chosen once, at first install; an existing install keeps its own.
if [[ -n "${SPACEWORKS_FRONTEND:-}" && -f .env ]]; then
  installed_frontend="$(deployment_value SPACEWORKS_RUN_FRONTEND)"
  [[ "$installed_frontend" == no && "$SPACEWORKS_FRONTEND" == api-only || "$installed_frontend" != no && "$SPACEWORKS_FRONTEND" == full ]] \
    || { echo "This install already runs $([[ "$installed_frontend" == no ]] && echo API-only || echo Full); --frontend cannot change it. See docs/self-hosting.md, 'API-only and external storage'." >&2; exit 64; }
fi
case "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" in
  full) ;;
  free) export SPACEWORKS_DEPLOYMENT_PROFILE ;;
  *) echo 'Use --profile full (default) or --profile free.' >&2; exit 64 ;;
esac
if [[ "$BUILD_FROM_SOURCE" == 1 ]]; then
  export SPACEWORKS_COMPOSE_BUILD_LAYER=1
  export SPACEWORKS_HOST_CONFIG_BUILD=1
  HOST_CONFIG_IMAGE="spaceworks-host-configure:local"
else
  unset SPACEWORKS_COMPOSE_BUILD_LAYER
  export SPACEWORKS_HOST_CONFIG_BUILD=0
  HOST_CONFIG_IMAGE="${MAKERSPACE_BACKEND_IMAGE:-ghcr.io/spaceworks-labs/spaceworks-backend}:${MAKERSPACE_IMAGE_TAG:-latest}"
fi

say()  { printf '\n\033[1;36m%s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m%s\033[0m\n' "$*"; }
die()  { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }

# Keeps the installer below the repository's file-size ceiling while sharing no
# ambient database pointer values with the privileged configuration helper.
source "$ROOT/scripts/setup-host-orchestration.sh"
source "$ROOT/scripts/spaceworks-repository.sh"
source "$ROOT/scripts/cleanup-run-once.sh"
source "$ROOT/scripts/setup-proxy-config.sh"

# Questionnaire precedes Docker checks, image pulls and writes to the checkout.
source "$ROOT/scripts/setup-questions.sh"
# Opt-in free profile: write its private environment and stop before any Docker step.
# Nothing here runs unless the free profile was explicitly selected.
prepare_free_profile() {
  source "$ROOT/scripts/setup-write-environment.sh"
  if [[ -f .env ]]; then
    grep -qx "SPACEWORKS_DEPLOYMENT_PROFILE='free'" .env \
      || die 'This directory already holds a full-server installation; prepare the free profile in a new directory.'
    check_only_stored_keys .env
    say 'Found an existing free-profile .env - keeping your settings and secrets.'
  else
    write_free_profile_environment
    say 'Wrote the private free-profile .env with generated secrets.'
  fi
  free_profile_notice
  echo '  Next: replace the placeholder hosts and buckets, add DATABASE_URL, the maintenance database'
  echo '  URL, storage credentials/capabilities and the email provider in .env, then follow'
  echo '  docs/deploy/cloud-free.md (release job, docker-compose.free.yml and the external tick).'
  print_key_backup_notice
  exit 0
}
if [[ "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" == free ]] \
    && [[ "$SETUP_NON_INTERACTIVE" == 1 || -f .env ]]; then
  prepare_free_profile
fi
if [[ "$SETUP_NON_INTERACTIVE" == 1 ]]; then
  [[ -n "$ANSWERS_ARG" ]] || die '--non-interactive requires --answers-file.'
  load_noninteractive_answers "$ANSWERS_ARG" || exit $?
fi
if [[ "${ANSWERS_CONFIRMED:-}" == yes ]]; then
  validate_setup_login_answers || die 'Invalid sign-in choices.'
elif [[ -f .spaceworks-answers ]]; then
  load_setup_answers "$ROOT/.spaceworks-answers" || die 'Invalid private answers file.'
elif [[ ! -f .env ]]; then
  ask_setup_questions || exit $?
  [[ "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" != free ]] || prepare_free_profile
  persist_setup_answers "$ROOT/.spaceworks-answers"
fi

if [[ ! -f .env ]]; then check_outside_email_tls || exit $?; fi

# 1. Docker must be installed and running.
command -v docker >/dev/null 2>&1 || die "Docker is missing. On Linux, run install.sh to install it; on Windows, install Docker Desktop."
docker info >/dev/null 2>&1 || die "Docker is inaccessible. On Linux, run sudo systemctl start docker and sudo usermod -aG docker \$(id -un), then sign out and back in. On Windows, start Docker Desktop."
docker compose version >/dev/null 2>&1 || die "The 'docker compose' plugin is missing. Update Docker Desktop."
source "$ROOT/scripts/installer/compose-capabilities.sh"
probe_compose_capabilities || die 'Compose lacks the required overlay/CLI capabilities.'
# Serialize source setup as well as install.sh retries before writing environment.
source "$ROOT/scripts/installer/setup-lock.sh"
acquire_setup_lock || die "Could not acquire $SETUP_LOCK_DIR. Check whether setup or update is running. If neither is active and the lock directory is stale, remove its stale owner file (if present), then run: rmdir -- $(printf '%q' "$SETUP_LOCK_DIR")"
trap release_setup_lock EXIT
# Existing hosts are locked before any environment backfill. A fresh host's shared
# operation lock is acquired by prepare_compose_wrapper immediately after creation.
if [[ -f "$ROOT/.env" ]]; then
  source "$ROOT/scripts/installer/host-paths.sh"
  resolve_host_paths || exit $?
  [[ ! -f "$OPS_HOST_DIR/operation.lock" ]] || lock_setup_operation || die 'Another host operation is running.'
fi

source "$ROOT/scripts/setup-first-run.sh"
source "$ROOT/scripts/setup-write-environment.sh"
source "$ROOT/scripts/installer/key-backfill.sh"
# Everything that can refuse comes before the first change of the settings.
configure_release_repository || die 'Invalid GitHub repository.'
plan_key_backfill
apply_key_backfill
backfill_absent_continuity_keys || die 'Could not add the missing encryption keys.'
source "$ROOT/scripts/retire-update-tombstone.sh"
retire_update_tombstone
source "$ROOT/scripts/retire-update-polling.sh"
retire_update_polling
if ! env_file_has SPACEWORKS_REPOSITORY .env; then
  env_file_update .env "SPACEWORKS_REPOSITORY=$SPACEWORKS_REPOSITORY"
fi
if [[ "$BUILD_FROM_SOURCE" == 0 ]]; then
  HOST_CONFIG_IMAGE="$MAKERSPACE_BACKEND_IMAGE:${MAKERSPACE_IMAGE_TAG:-latest}"
fi
if ! env_file_has SPACEWORKS_EDITION .env; then
  env_file_update .env SPACEWORKS_EDITION=makerspace
fi
# Existing installations predate the non-owner runtime database role. The privileged
# orchestration bootstrap creates/re-keys it before migrations or application startup.
if ! env_file_has POSTGRES_APP_PASSWORD .env; then
  made="$(rand_key 32)" && env_file_update .env "POSTGRES_APP_PASSWORD=$made" || die 'The database password could not be made and saved.'
fi
if ! env_file_has SPACEWORKS_SCHEDULER_MODE .env; then
  env_file_update .env SPACEWORKS_SCHEDULER_MODE=image
fi
source "$ROOT/scripts/setup-write-environment.sh"
source "$ROOT/scripts/installer/environment-continuity.sh"
forward_installer_environment || die 'Could not preserve explicit deployment settings.'
for selector in SPACEWORKS_OPS_HOST_DIR SPACEWORKS_HOST_STATE_DIR; do
  if ! env_file_has "$selector" .env; then
    value="${!selector:-}"
    if [[ -z "$value" ]]; then
      [[ "$selector" == SPACEWORKS_OPS_HOST_DIR ]] && value=/var/lib/spaceworks/ops || value=/var/lib/spaceworks/host
    fi
    env_setting "$selector" "$value"
  fi
done
chmod 600 .env
mkdir -p "$ROOT/backups"
chmod 700 "$ROOT/backups"
source "$ROOT/scripts/installer/setup-state.sh"
checkpoint_install environment
prepare_setup_proxy || die 'Could not write the nginx example; see docs/self-hosting.md.'
# Outside services (database, Redis, storage, email) are tested before the database pointer is
# written or anything starts, so a typo never leaves a half-initialised install.
source "$ROOT/scripts/installer/outside-checks.sh"
run_outside_checks || die 'An outside service failed its test; fix it as described above, then run setup again.'
prepare_compose_wrapper
ensure_station_pepper; ensure_restore_key || die 'Could not make the restore key of this server; fix the message above and run setup again.'
checkpoint_install environment; deployment_services
if [[ "$BUILD_FROM_SOURCE" == 1 ]]; then
  say "Building and starting the app from source. The database is built on this first start; that can take up to 45 minutes and is not stuck. Progress: bash scripts/spaceworks-compose.sh bundled logs -f migrate"
  ${COMPOSE[@]+"${COMPOSE[@]}"} up -d --build || { explain_migration_memory; die 'The app did not start; see the message above.'; }
else
  say "Pulling release images. The database is built on this first start; that can take up to 45 minutes and is not stuck. Progress: bash scripts/spaceworks-compose.sh bundled logs -f migrate"
  ${COMPOSE[@]+"${COMPOSE[@]}"} pull
  ${COMPOSE[@]+"${COMPOSE[@]}"} up -d || { explain_migration_memory; die 'The app did not start; see the message above.'; }
fi

# The deployment operation lock must be the same inode for backend, worker, beat and
# the privileged host scripts. Docker performs the ownership step so setup does not
# require host sudo merely to create uid 10001's bind mount.
if ! env_file_has BACKUP_AGE_RECIPIENT .env; then
  BACKUP_RECIPIENT="$(ensure_platform_key /var/lib/spaceworks/ops/work/age-identity.txt)" \
    || die 'Could not make the platform key; fix the message above and run setup again.'
  env_file_update .env "BACKUP_AGE_RECIPIENT=$BACKUP_RECIPIENT"
  checkpoint_install services
  refresh_compose_config
  ${COMPOSE[@]+"${COMPOSE[@]}"} up -d
  BACKEND_RECREATED=1
fi
if ! env_file_has BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY .env; then
  SIGNING_PAIR="$(${COMPOSE[@]+"${COMPOSE[@]}"} exec -T "$APP_SERVICE" python -c 'from apps.ed25519 import encode_key,generate_keypair; p,q=generate_keypair(); print(encode_key(p)); print(encode_key(q))' | tr -d '\r')"
  env_file_update .env "BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY=${SIGNING_PAIR%%$'\n'*}" "BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY=${SIGNING_PAIR##*$'\n'}"
  checkpoint_install services
  refresh_compose_config
  ${COMPOSE[@]+"${COMPOSE[@]}"} up -d
  BACKEND_RECREATED=1
fi
if [[ "${BACKEND_RECREATED:-0}" == 1 ]]; then
  # The website edge resolved the backend address when it started; the key steps
  # above recreated the backend, so recreate the edge as the updater does.
  source "$ROOT/scripts/update-proxy-edges.sh"
  refresh_update_proxy_edges
fi
install_producer_capability

say "Waiting for the app to be ready..."
ready=0
for _ in $(seq 1 60); do
  if ${COMPOSE[@]+"${COMPOSE[@]}"} exec -T "$APP_SERVICE" python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health/readiness/', timeout=3)" >/dev/null 2>&1; then
    ready=1; break
  fi
  sleep 3
done
[ "$ready" = 1 ] || die "The app did not become ready in time. Check logs with: ${COMPOSE[*]} logs backend"
qualify_setup_storage || die 'External storage qualification failed; fix the storage configuration and rerun setup.'
source "$ROOT/scripts/installer/completion.sh"
verify_full_host_completion "$ROOT/scripts" || die 'Required full-host runtime checks failed.'
echo 'Email: set the mail server in the staff console (Platform settings, Email) and use "Send a test email to me" there before you invite people. Outside services you add later are not part of this check.'
source "$ROOT/scripts/installer/retention-schedule.sh"
configure_retention_maintenance install "$ROOT/scripts" || die 'Daily retention maintenance could not be installed; retry setup.'

if [ "$FIRST_RUN" = 1 ]; then
  say "Creating your admin account and makerspace..."
  save_bootstrap_credential
  configure_setup_instance
  configure_setup_domain
  configure_setup_identity_provider \
    || die 'Could not add the Supabase/Firebase sign-in provider. Check the project details and retry setup, or add it later in the staff console, under Platform settings, Single sign-on.'

  setup_areas_json | ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T backend --role management \
    python manage.py apply_setup_areas --makerspace "$MS_SUBDOMAIN" --actor "$ADMINUSER" --first-setup --answers-json - \
    || die 'Could not apply confirmed areas and settings. The private answers are retained for retry.'
  echo 'Areas and settings are in place. Change them later with scripts/update.sh --modules-only or staff settings.'

  if [ -n "$STRIPE_SECRET_KEY" ]; then
    configure_setup_stripe || die 'Could not safely save the online-payment credentials. Private answers are retained; resolve the settings error and retry setup.'
  fi

  if [[ "${INSTALL_RUNNER:-N}" =~ ^[Yy] ]]; then
    bash "$ROOT/scripts/install-runner.sh" \
      || die 'Runner installation failed. Retry with bash scripts/install-runner.sh.'
  fi

  checkpoint_install configured
  say "All done!"
  rm -f -- "$ROOT/.spaceworks-answers"
  if [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" == no && -z "${SITE_ORIGINS:-}" ]]; then
    echo "  Install: API-only, no website (admin: $ADMINUSER). Email links use $(deployment_value PUBLIC_APP_BASE_URL) until PUBLIC_APP_BASE_URL is changed in .env."
  elif [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" == no ]]; then
    echo "  Website (hosted elsewhere): $(deployment_value PUBLIC_APP_BASE_URL) (admin: $ADMINUSER)"
  else
    echo "  Website: $(deployment_value PUBLIC_APP_BASE_URL) (admin: $ADMINUSER)"
  fi
  echo "  API: $([[ "$HTTPS_MODE" == 1 ]] && echo http || echo https)://$WEBHOST/api"
  if [[ "$(deployment_value CONTROL_PLANE_PROXY)" == true ]]; then
    echo "  Control panel: $(deployment_value PUBLIC_APP_BASE_URL)/control/"
  else
    echo "  Control panel (/control/): off (see docs/self-hosting.md, 'Reaching the control plane')"
  fi
  tunnel_port="$(deployment_value CONTROL_PLANE_TUNNEL_PORT)"
  if [[ -n "$tunnel_port" ]]; then
    echo "  SSH tunnel: ssh -L 8443:127.0.0.1:$tunnel_port <you>@<this server>, then https://localhost:8443/control/"
  fi
  [ "$GEN_PASS" != 1 ] || echo "  Admin password: made for you and saved in $ROOT/.spaceworks-bootstrap-credential.json (private; you choose a new one at first sign-in)."
  [[ "${SPACEWORKS_INSTALL_REPOSITORY_PINNED:-0}" == 1 ]] || { source "$ROOT/scripts/installer/operator-commands.sh"; print_operator_commands "$ROOT" "$(deployment_value SPACEWORKS_OPS_HOST_DIR)"; }
  print_key_backup_notice "$(deployment_value SPACEWORKS_OPS_HOST_DIR)"
  echo
  if [[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" == no && -z "${SITE_ORIGINS:-}" ]]; then
    echo "Next: connect your mobile app or integration to the API above. The staff console needs a website: host one and set its origin, or use /control/ (see docs/self-hosting.md)."
  else
    echo "Next: open $(deployment_value PUBLIC_APP_BASE_URL)/admin, sign in as $ADMINUSER and set up two-step sign-in."
    echo "      The guided setup on your dashboard then walks you through name, logo, hours, areas and staff."
  fi
else
  say "App started with the existing settings; first-run admin and makerspace creation was skipped."
  echo "  Email: set the mail server in the staff console (Platform settings, Email) and use \"Send a test email to me\" before you invite people."
fi

cleanup_run_once_jobs || warn "Could not remove finished start-up jobs."

checkpoint_install complete
