#!/usr/bin/env bash
# Move one component of a running install between this server and an outside service (decision 239).
# Redis can also be switched to none (cron mode: no Redis, no worker, scheduled jobs from a scheduler loop).
#   bash scripts/switch-services.sh status
#   bash scripts/switch-services.sh redis | email | storage [--files-copied] | database
#   bash scripts/switch-services.sh undo      (put the settings from before an unfinished switch back)
#   bash scripts/switch-services.sh menu      (the installer's "Change outside services" choice)
# Nothing that holds data moves silently: a database switch is refused with the exact data-move
# steps, and a storage switch needs --files-copied once you have copied the objects yourself.
set -euo pipefail

SWITCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${SPACEWORKS_UPDATE_INSTALL_DIR:-$(cd "$SWITCH_DIR/.." && pwd)}"
cd "$ROOT"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT" SPACEWORKS_STATIC_ENV_FILE="$ROOT/.env"
source "$SWITCH_DIR/install-owner.sh"
require_install_owner "$SWITCH_DIR/switch-services.sh" "$@"
say() { printf '[Space Works services] %s\n' "$*"; }
die() { printf '[Space Works services] ERROR: %s\n' "$*" >&2; exit 1; }
refuse() { printf '[Space Works services] %s\n' "$*" >&2; exit 64; }
source "$SWITCH_DIR/compose-deployment.sh"
source "$SWITCH_DIR/setup-question-input.sh"
source "$SWITCH_DIR/setup-write-environment.sh"
source "$SWITCH_DIR/installer/outside-checks.sh"
[[ -f "$ROOT/.env" ]] || die 'No .env here: run setup.sh first.'

COMPONENT="${1:-status}"; FILES_COPIED=0
[[ "${2:-}" != --files-copied ]] || FILES_COPIED=1
# Installer entry: pick the component from a short menu. Enter (or anything else) cancels.
if [[ "$COMPONENT" == menu ]]; then
  SWITCH_MENU_TTY="${SPACEWORKS_INSTALL_TEST_TTY:-/dev/tty}"
  printf '%s
' 'Change outside services - which one?' '  1) Database   2) Redis   3) File storage   4) Email' >&2
  printf 'Choose 1-4 [Enter = cancel]: ' >&2
  IFS= read -r menu_choice < "$SWITCH_MENU_TTY" || menu_choice=''
  case "$menu_choice" in
    1) COMPONENT=database ;;
    2) COMPONENT=redis ;;
    3) COMPONENT=storage
       printf 'Have you already copied the objects to the new storage? [y/N]: ' >&2
       IFS= read -r menu_copied < "$SWITCH_MENU_TTY" || menu_copied=''
       [[ ! "$menu_copied" =~ ^[Yy] ]] || FILES_COPIED=1 ;;
    4) COMPONENT=email ;;
    *) echo 'Cancelled; nothing was changed.'; exit 130 ;;
  esac
fi
SETUP_NON_INTERACTIVE=0
open_question_terminal() {
  { exec 3</dev/tty; } 2>/dev/null || refuse 'This service switch requires an interactive terminal.'
  offer_undo
}

show_status() {
  local db redis storage
  db="$(deployment_value SPACEWORKS_DATABASE)"; redis="$(deployment_value SPACEWORKS_REDIS)"
  storage="$(deployment_value SPACEWORKS_STORAGE)"
  printf 'Database: %s\nRedis:    %s\nStorage:  %s\nEmail:    %s\nWebsite:  %s\n' \
    "$([[ "$db" == external ]] && echo 'outside PostgreSQL' || echo 'on this server')" \
    "$(case "$redis" in external) echo 'outside Redis' ;; none) echo 'none (cron mode: no Redis or worker)' ;; *) echo 'on this server' ;; esac)" \
    "$([[ "$storage" == external ]] && echo 'outside S3-compatible storage' || echo 'on this server')" \
    "$([[ -n "$(deployment_value EMAIL_HOST)" ]] && echo "SMTP $(deployment_value EMAIL_HOST)" || echo 'set in the staff console, Platform settings > Email')" \
    "$([[ "$(deployment_value SPACEWORKS_RUN_FRONTEND)" == no ]] && echo 'not on this server (API-only)' || echo 'on this server')"
}

refuse_database_switch() {
  cat >&2 <<'MESSAGE'
Switching the database moves every record, so it is never done silently or in place.
Use the backup and restore tools that already ship with Space Works:
  1. Back up now: Settings > Backups (or the pre-update dump that scripts/update.sh writes to backups/).
  2. Install a NEW copy of Space Works that points at the new database: run setup.sh in a new folder,
     choose "An outside server" under Outside services, and give an EMPTY database (setup refuses a
     database that already has tables, so nothing is overwritten).
  3. In the new install, restore the backup: scripts/import-backup.sh <archive> <superadmin>.
  4. Check the new install, then retire the old one. The old database is untouched until you remove it.
Going from an outside database back to this server follows the same steps in reverse.
MESSAGE
  exit 64
}

# The previous settings (and the storage description beside them) wait here until the switch has succeeded.
BEFORE="$ROOT/.env.before-services"
STORAGE_FACTS="$ROOT/storage-config/capabilities.json"
SWITCH_PENDING=0

# Put the previous settings back. Only for the holder of the update lock.
restore_previous_services() {
  local temporary
  if [[ -f "$STORAGE_FACTS.before-services" ]]; then mv -fT -- "$STORAGE_FACTS.before-services" "$STORAGE_FACTS" || return; fi
  temporary="$(umask 077; mktemp "$ROOT/.env.new.XXXXXX")" || return
  if ! cp -p -- "$BEFORE" "$temporary" || ! env_file_publish "$temporary" "$ROOT/.env"; then
    rm -f -- "$temporary"
    return 1
  fi
  SWITCH_PENDING=0
  rm -f -- "$BEFORE"
}

# Runs however the switch ends: a refusal, Ctrl-C, a closed connection. Until the new settings are applied,
# nothing may be left that tells the next command to start a service nobody has tested.
finish_switch() {
  local status=$?
  trap '' INT TERM HUP
  trap - EXIT
  set +e
  if [[ "$SWITCH_PENDING" == 1 ]]; then
    # apply-settings.sh took the lock over. The subshell keeps a refusal from ending this one.
    if [[ "${UPDATE_LOCK_HELD:-0}" != 1 ]] && ( acquire_update_lock ) >/dev/null 2>&1; then UPDATE_LOCK_HELD=1; fi
    if [[ "${UPDATE_LOCK_HELD:-0}" == 1 ]] && restore_previous_services; then
      say 'The switch did not finish. Your previous settings are back.' >&2
    else
      printf '[Space Works services] ERROR: The previous settings could not be put back. Run: bash %q undo\n' "$SWITCH_DIR/switch-services.sh" >&2
    fi
  fi
  release_update_lock
  exit "$status"
}

lock_services() {
  source "$SWITCH_DIR/installer/host-paths.sh"
  resolve_host_paths || exit $?
  LOCK_DIR="$ROOT/.spaceworks-update.lock"
  source "$SWITCH_DIR/update-lock.sh"
  trap finish_switch EXIT
  acquire_update_lock
  refuse_unfinished_update
  check_only_stored_keys "$ROOT/.env"
}

# A switch that lost its power keeps the previous settings beside the new, untested ones.
unfinished_switch() { [[ -f "$BEFORE" && ! -L "$BEFORE" ]] && ! cmp -s -- "$BEFORE" "$ROOT/.env"; }

undo_switch() {
  unfinished_switch || { say 'No unfinished switch; nothing to put back.'; return 0; }
  lock_services
  restore_previous_services || die 'The previous settings could not be put back. Nothing else was changed.'
  say "Your previous settings are back. If a command says that the settings changed, run: bash $(printf %q "$SWITCH_DIR/apply-settings.sh")"
}

offer_undo() {
  local answer
  unfinished_switch || return 0
  echo "An earlier switch did not finish. Settings that differ: $(env_file_changed_names "$BEFORE" "$ROOT/.env" | paste -sd ' ' -)"
  question answer 'Put the settings from before that switch back?' Y choices:Y,y,yes,YES,N,n,no,NO || die 'Cancelled.'
  if [[ "$answer" =~ ^[Yy] ]]; then
    undo_switch
    say 'Start the switch again when you are ready.'
    exit 0
  fi
  rm -f -- "$BEFORE" "$STORAGE_FACTS.before-services"
}

# Remove the named keys from .env, keeping the previous file until the switch has succeeded.
# The running app is looked up first: Compose refuses once the settings differ from their record, and
# only apply-settings.sh makes the new one.
rewrite_env() {
  local container
  lock_services
  container="$("$ROOT/scripts/spaceworks-compose.sh" bundled ps -q backend)" && [[ -n "$container" ]] \
    && HOST_CONFIG_IMAGE="$(docker inspect --format '{{.Image}}' "${container%%$'\n'*}")" \
    && [[ -n "$HOST_CONFIG_IMAGE" ]] || die 'Could not inspect the backend service. Nothing was changed.'
  export HOST_CONFIG_IMAGE
  rm -f -- "$STORAGE_FACTS.before-services"
  [[ ! -f "$STORAGE_FACTS" ]] || cp -p -- "$STORAGE_FACTS" "$STORAGE_FACTS.before-services"
  cp -p -- "$ROOT/.env" "$BEFORE.new" && env_file_flush "$BEFORE.new" && mv -fT -- "$BEFORE.new" "$BEFORE" \
    || die 'Could not keep the previous settings. Nothing was changed.'
  SWITCH_PENDING=1
  env_file_update "$ROOT/.env" "${@/#/-}"
  chmod 600 "$ROOT/.env"
}

# Test the new settings, then apply them with the control-plane applier (refreshes the topology
# record, restarts, probes). It takes the lock itself. finish_switch puts the previous .env back on a failure.
apply_services() {
  run_outside_checks || die 'The new service failed its test, so nothing was switched.'
  release_update_lock
  { exec 8>&-; } 2>/dev/null || true
  SPACEWORKS_SERVICE_SWITCH=1 bash "$SWITCH_DIR/apply-settings.sh" \
    || die "Applying failed. When your previous settings are back, run: bash $(printf %q "$SWITCH_DIR/apply-settings.sh")"
  SWITCH_PENDING=0
  rm -f -- "$BEFORE" "$STORAGE_FACTS.before-services" \
    || die 'The switch succeeded. Remove .env.before-services, which still holds the previous credentials.'
  say 'Done. Check the site, then run the install-and-update guide checks (docs/install-and-update.md, Hybrid setup).'
}

switch_redis() {
  local current choice url confirm
  open_question_terminal
  current="$(deployment_value SPACEWORKS_REDIS)"; current="${current:-bundled}"
  ask_outside_redis || die 'Cancelled.'
  choice="$(redis_choice_word "$REDIS_CHOICE")"
  [[ "$choice" != external ]] || url="$(normalize_redis_url "$EXTERNAL_REDIS_URL")"
  [[ "$choice" != "$current" || "$choice" == external ]] || { say "Redis is already set to $choice; nothing to change."; return 0; }
  echo 'Jobs still waiting in the current Redis are dropped by this switch; scheduled work resumes on its own.'
  [[ "$choice" != none ]] || echo 'Cron mode stops the worker and beat containers; scheduled jobs then run from the scheduler loop once a minute.'
  question confirm 'Switch Redis now?' N choices:Y,y,yes,YES,N,n,no,NO || die 'Cancelled.'
  [[ "$confirm" =~ ^[Yy] ]] || die 'Cancelled; nothing changed.'
  rewrite_env SPACEWORKS_REDIS CELERY_BROKER_URL CACHE_URL LIVE_REDIS_URL
  env_setting SPACEWORKS_REDIS "$choice"
  [[ "$choice" != external ]] || env_setting CELERY_BROKER_URL "$url"
  apply_services
}

switch_email() {
  open_question_terminal
  ADMINEMAIL=''
  ask_outside_email || return $?
  if [[ "$EMAIL_CHOICE" == 2 && "$SMTP_TEST" =~ ^[Yy] ]]; then
    question ADMINEMAIL 'Send the test email to' '' email || die 'Cancelled.'
  fi
  rewrite_env EMAIL_HOST EMAIL_PORT EMAIL_HOST_USER EMAIL_HOST_PASSWORD EMAIL_USE_TLS EMAIL_USE_SSL DEFAULT_FROM_EMAIL
  [[ "$EMAIL_CHOICE" != 2 ]] || write_outside_environment_email
  apply_services
}

write_outside_environment_email() {
  env_setting EMAIL_HOST "$SMTP_HOST"; env_setting EMAIL_PORT "$SMTP_PORT"
  env_setting EMAIL_HOST_USER "$SMTP_USER"; env_setting EMAIL_HOST_PASSWORD "$SMTP_PASSWORD"
  env_setting EMAIL_USE_TLS "$(! outside_smtp_ssl && [[ "$SMTP_TLS" =~ ^[Yy] ]] && echo True || echo False)"
  env_setting EMAIL_USE_SSL "$(outside_smtp_ssl && echo True || echo False)"
  env_setting DEFAULT_FROM_EMAIL "$SMTP_FROM"
}

switch_storage() {
  [[ "$FILES_COPIED" == 1 ]] || {
    cat >&2 <<'MESSAGE'
Storage holds your evidence photos, so objects are not copied automatically.
1. Create the two buckets at the new provider and copy the objects first, for example with the MinIO client:
     mc alias set old <old endpoint> <key> <secret> && mc alias set new <new endpoint> <key> <secret>
     mc mirror old/<private bucket> new/<private bucket> && mc mirror old/<public bucket> new/<public bucket>
2. Then run: bash scripts/switch-services.sh storage --files-copied
MESSAGE
    exit 64
  }
  open_question_terminal
  HTTPS_MODE=1; [[ "$(deployment_value ENABLE_HTTPS)" != true ]] || HTTPS_MODE=2
  ask_outside_storage || die 'Cancelled.'
  [[ "$STORAGE" == 2 ]] || refuse 'Moving files back onto this server is a reinstall-time choice; see docs/install-and-update.md, Hybrid setup.'
  rewrite_env SPACEWORKS_STORAGE AWS_S3_ENDPOINT_URL AWS_S3_PUBLIC_ENDPOINT_URL AWS_S3_REGION_NAME AWS_ACCESS_KEY_ID \
    AWS_SECRET_ACCESS_KEY AWS_STORAGE_BUCKET_NAME PUBLIC_IMAGE_BUCKET PUBLIC_IMAGE_BASE_URL STORAGE_PRESIGN_METHOD \
    STORAGE_CAPABILITIES_FILE STORAGE_DOMAIN STORAGE_CADDY_CONFIG MINIO_CORS_ALLOWED_ORIGINS
  env_setting SPACEWORKS_STORAGE external
  env_setting AWS_S3_ENDPOINT_URL "$S3_ENDPOINT"; env_setting AWS_S3_PUBLIC_ENDPOINT_URL "${S3_PUBLIC_ENDPOINT:-$S3_ENDPOINT}"
  env_setting AWS_S3_REGION_NAME "$S3_REGION"; env_setting AWS_ACCESS_KEY_ID "$S3_ACCESS_KEY"
  env_setting AWS_SECRET_ACCESS_KEY "$S3_SECRET_KEY"; env_setting AWS_STORAGE_BUCKET_NAME "$PRIVATE_BUCKET"
  env_setting PUBLIC_IMAGE_BUCKET "$IMAGE_BUCKET"; env_setting PUBLIC_IMAGE_BASE_URL "$IMAGE_BASE_URL"
  env_setting STORAGE_PRESIGN_METHOD "$PRESIGN_METHOD"
  write_storage_capabilities_file
  env_setting STORAGE_CAPABILITIES_FILE /run/spaceworks-storage/capabilities.json
  apply_services
}

case "$COMPONENT" in
  status) show_status ;;
  undo) undo_switch ;;
  database) refuse_database_switch ;;
  redis) switch_redis ;;
  email) switch_email ;;
  storage) switch_storage ;;
  *) refuse 'Usage: bash scripts/switch-services.sh status | menu | redis | email | storage [--files-copied] | undo | database' ;;
esac
