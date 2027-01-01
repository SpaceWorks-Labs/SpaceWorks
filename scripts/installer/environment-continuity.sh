#!/usr/bin/env bash
# Append explicitly supplied settings only. The installed dotenv remains authoritative.
# Never invent account/event key material or replace an existing (even empty) value.
declare -F check_only_stored_keys >/dev/null || source "$(dirname "${BASH_SOURCE[0]}")/../compose-deployment.sh"

installer_environment_names() {
  local names=(
    ACCOUNT_SAVED_DETAILS_ENABLED ACCOUNT_PII_KEY_BROKER ACCOUNT_PII_MASTER_KEY
    ACCOUNT_PII_MASTER_KEY_PREVIOUS ACCOUNT_PII_AWS_KMS_KEY_ID
    ACCOUNT_SAVED_ASSET_BUDGET_BYTES ACCOUNT_SAVED_RESUME_SCAN_REQUIRED ACCOUNT_SAVED_RESUME_SCANNER
    EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION EVENT_REGISTRATION_CREDENTIAL_KEYS
    EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY
    SPACEWORKS_DEPLOYMENT_MODE SPACEWORKS_DEPLOYMENT_PROFILE SPACEWORKS_DEPLOYMENT_ID
    DATABASE_CONNECTION_MODE DATABASE_MAINTENANCE_CONNECTION_MODE MANAGED_POSTGRES
    CLOUD_SCRATCH_DATABASES_FILE CLOUD_TASK_PROFILE CLOUD_SCHEDULER CRON_INTERVAL_SECONDS
    CELERY_BROKER_URL CELERY_RESULT_BACKEND CELERY_TASK_ALWAYS_EAGER CACHE_URL LIVE_REDIS_URL
    CONN_MAX_AGE CONN_HEALTH_CHECKS DISABLE_SERVER_SIDE_CURSORS
    STORAGE_PRESIGN_METHOD STORAGE_CAPABILITIES_FILE STORAGE_CAPABILITY_TTL_SECONDS
    AWS_SESSION_TOKEN EMAIL_PROVIDER EMAIL_PROVIDER_CONFIG_FILE EMAIL_PROVIDER_WEBHOOKS_ENABLED
    EMAIL_BACKEND DEFAULT_FROM_EMAIL EMAIL_HOST EMAIL_PORT EMAIL_HOST_USER EMAIL_HOST_PASSWORD
    EMAIL_USE_TLS EMAIL_USE_SSL EMAIL_TIMEOUT
    FREE_TICK_INGRESS_LIMIT_PER_MINUTE FREE_MAX_PROMOTION_BYTES
    TRUST_FORWARDED_HOST TRUSTED_EDGE_CIDRS TRUSTED_EDGE_UPSTREAM_HOSTS TRUSTED_EDGE_INGRESS_SECRET
    FREE_TICK_SECRET FREE_TICK_INTERVAL_SECONDS FREE_TICK_BUDGET_SECONDS FREE_TICK_RATE_LIMIT_PER_MINUTE
    FREE_DB_CAP_BYTES FREE_OBJECT_CAP_BYTES FREE_EMAIL_DAILY_CAP FREE_EMAIL_MONTHLY_CAP
    FREE_EMAIL_ACCOUNT_KEY FREE_EMAIL_PROVIDER FREE_EMAIL_ACCOUNTS FREE_EMAIL_RESET_TIMEZONE
    SPACEWORKS_INSTALLER_TEST_EMAIL SPACEWORKS_INSTALLER_REQUIRED_PROBES
  )
  printf '%s\n' "${names[@]}"
}

# The other keys that saved data depends on (continuity.json). A new server takes the ones it is given, for example
# from the settings of a lost server, and makes the rest. Compose lets a key in the shell win over the settings
# file, so one that the file does not hold would encrypt data now and be gone at the next start: it is refused.
RECOVERED_KEY_NAMES=(SECRET_KEY EVENT_STATION_PIN_PEPPER API_CLIENT_ENC_KEY AUDIT_MAC_MASTER_KEY PII_MASTER_KEY
  PII_SEARCH_HASH_KEY SECRET_KEY_FALLBACKS PII_MASTER_KEY_PREVIOUS MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS
  HMAC_SECRET CRON_SECRET)

# NAME as it was given, else what the command after it makes. Fails when that command made no whole key.
given_or_new() {
  local name="$1" value; shift
  value="${!name:-}"
  if [[ -z "$value" ]]; then
    value="$("$@")" && [[ -n "$value" ]] && (check_key_form "$name" "$value") 2>/dev/null \
      || { echo "$name could not be made on this server. Run the command again." >&2; return 1; }
  fi
  printf '%s' "$value"
}

# The value first: a failure inside an argument is lost, and the key would be saved empty.
save_key() {
  local value
  value="$(given_or_new "$@")" || die "$1 was not saved."
  env_setting "$1" "$value"
}
save_password() {
  local value
  value="$(rand_key "$2")" || die "$1 could not be made on this server. Run the command again."
  env_setting "$1" "$value"
}

check_key_form() {
  local ENV_QUOTED ring='[[:space:]]*"[1-9][0-9]*"[[:space:]]*:[[:space:]]*"[A-Za-z0-9+/]{43}="[[:space:]]*'
  case "$1" in
    EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY) [[ "$2" =~ ^[A-Za-z0-9+/]{43}=$ ]] ;;
    EVENT_REGISTRATION_CREDENTIAL_KEYS) [[ "$2" =~ ^\{$ring(,$ring)*\}$ ]] ;;
    API_CLIENT_ENC_KEY|AUDIT_MAC_MASTER_KEY|PII_MASTER_KEY|PII_MASTER_KEY_PREVIOUS|ACCOUNT_PII_MASTER_KEY|ACCOUNT_PII_MASTER_KEY_PREVIOUS)
      [[ "$2" =~ ^[A-Za-z0-9+/_-]{43}=$ ]] ;;
    PII_SEARCH_HASH_KEY) [[ "$2" =~ ^[A-Za-z0-9+/_-]{43}=?$ ]] ;;
    EVENT_STATION_PIN_PEPPER|PUSH_TOKEN_HMAC_KEY) (( ${#2} >= 32 )) ;;
    TRUSTED_EDGE_INGRESS_SECRET) (LC_ALL=C; [[ "$2" =~ ^[!-~]+$ ]] && ((${#2} >= 32 && ${#2} <= 256))) ;;  # config/cloud_settings/configuration.py
  esac || die "$1 is not a complete key. Copy the whole value from your saved settings, without the quotes around it. Nothing was changed."
  [[ "$2" != *\\* ]] || die "$1 contains a backslash; a restore could not put it back. Nothing was changed."
  env_quote "$1" "$2" || die "$1 cannot be written to the settings file. Nothing was changed."
}

# What wraps the keys of Saved details: the stored word, else the given one, which forward_installer_environment saves.
account_key_broker() {
  local broker
  if env_file_has ACCOUNT_PII_KEY_BROKER "$ROOT/.env"; then broker="$(deployment_value ACCOUNT_PII_KEY_BROKER)" || return
  else broker="${ACCOUNT_PII_KEY_BROKER:-}"; fi
  printf '%s' "${broker:-local}"
}

# Without FILE: a new server, which takes every key in the right form. FILE is never given another key.
check_recovered_keys() {
  local file="${1:-}" name stored saved=saved
  if [[ -z "$file" ]]; then
    [[ "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" != free ]] || saved=''
    check_file_only_names "$ROOT/.env" "$saved" \
      || die "A new server has no settings file yet. Run the command again without these settings; afterwards put them into \
$ROOT/.env and run bash scripts/apply-settings.sh."
  fi
  for name in "${RECOVERED_KEY_NAMES[@]}"; do
    [[ -n "${!name:-}" ]] || continue
    if [[ -n "$file" ]]; then
      stored="$(stored_key "$name" "$file")" || return
      ! same_key "$name" "$stored" "${!name}" || continue
      [[ -z "$stored" ]] || refuse_other_stored_key "$name" "$file"
      # These two are added by apply_key_backfill, once it is proven that no data needs another one.
      [[ "$name" == PII_MASTER_KEY || "$name" == PII_SEARCH_HASH_KEY ]] || refuse_unknown_key "$name" "$file"
    fi
    check_key_form "$name" "${!name}"
  done
  # Ordinary settings (forward_installer_environment) that saved data or the edge in front depends on too.
  for name in ACCOUNT_PII_MASTER_KEY_PREVIOUS TRUSTED_EDGE_INGRESS_SECRET; do
    [[ -n "${!name:-}" ]] || continue
    if [[ -n "$file" ]] && env_file_has "$name" "$file"; then
      check_stored_key "$name" "$file" || return
    else
      check_key_form "$name" "${!name}"
    fi
  done
  [[ -z "${PII_MASTER_KEY:-}" ]] || ! same_key PII_MASTER_KEY "$PII_MASTER_KEY" "${PII_SEARCH_HASH_KEY:-}" \
    || die 'PII_MASTER_KEY and PII_SEARCH_HASH_KEY must be two different keys. Nothing was changed.'
}

# NAME is read from FILE only because of the keys in GIVEN.
read_beside() {
  env_file_value "$1" "$2" || { echo "$1 was read only because you gave $3. Nothing was changed. You can also run the command \
again without $3; the server goes on with the settings that it has." >&2; return 65; }
}

# The version says which key of EVENT_REGISTRATION_CREDENTIAL_KEYS is in use, so both must fit together.
check_key_ring_version() {
  local file="$1" ring="${EVENT_REGISTRATION_CREDENTIAL_KEYS:-}" name=EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION
  local given="${EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION:-}" stored version why
  [[ -n "$ring$given" ]] || return 0
  why="${ring:+EVENT_REGISTRATION_CREDENTIAL_KEYS}"; why="${why:-$name}"
  stored="$(read_beside "$name" "$file" "$why")" || return
  [[ -z "$given" ]] || ! env_file_has "$name" "$file" || check_stored_key "$name" "$file" || return
  [[ -n "$ring" ]] || ring="$(read_beside EVENT_REGISTRATION_CREDENTIAL_KEYS "$file" "$name")" || return
  version="${given:-${stored:-1}}"
  [[ -n "$ring" || "$version" != 1 ]] || return 0
  [[ "$version" =~ ^[1-9][0-9]*$ && "$ring" =~ \"$version\"[[:space:]]*: ]] || die "$name must be the number of a key \
in EVENT_REGISTRATION_CREDENTIAL_KEYS. Give both values from the same saved settings. Nothing was changed."
}

# The app refuses saved account details while their key is also another key (encryption.E101). Two keys that are both
# stored already are left alone: an update must not stop on them, and neither may be replaced here. So only a key that
# was given is compared, and no other one is read: a server that runs today may hold one that only Compose can read.
check_account_key_is_its_own() {
  local file="$1" name account other stored names=(PII_MASTER_KEY PII_SEARCH_HASH_KEY AUDIT_MAC_MASTER_KEY PUSH_TOKEN_HMAC_KEY SECRET_KEY)
  local given=''
  for name in ACCOUNT_PII_MASTER_KEY "${names[@]}"; do [[ -z "${!name:-}" ]] || given+="${given:+, }$name"; done
  [[ -n "$given" ]] || return 0
  stored="$(read_beside ACCOUNT_PII_MASTER_KEY "$file" "$given")" || return
  account="${stored:-${ACCOUNT_PII_MASTER_KEY:-}}"
  [[ -n "$account" ]] || return 0
  for name in "${names[@]}"; do
    [[ -z "$stored" || -n "${!name:-}" ]] || continue
    other="$(read_beside "$name" "$file" "$given")" || return
    [[ -z "$stored" || -z "$other" ]] || continue
    ! same_key ACCOUNT_PII_MASTER_KEY "$account" "${other:-${!name:-}}" \
      || die "ACCOUNT_PII_MASTER_KEY and $name must be two different keys. Nothing was changed."
  done
}

# The keys a new server never makes itself: only written when they were given. Then the names of all that were given:
# sudo drops an exported key without a word, and only this list shows it.
write_given_older_keys() {
  local name given=""
  for name in SECRET_KEY_FALLBACKS PII_MASTER_KEY_PREVIOUS MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS HMAC_SECRET CRON_SECRET \
    ACCOUNT_PII_MASTER_KEY_PREVIOUS TRUSTED_EDGE_INGRESS_SECRET; do
    [[ -z "${!name:-}" ]] || env_file_has "$name" "$SETTINGS_FILE" || env_setting "$name" "${!name}"
  done
  for name in "${SAVED_KEY_NAMES[@]}"; do [[ -z "${!name:-}" ]] || given+="${given:+, }$name"; done
  if [[ -n "$given" ]]; then echo "Keys taken from you: $given. Every other key is new."
  else echo 'You gave no keys, so every key of this server is new.'; fi
}

preserve_installer_environment() {
  local name result=''
  while IFS= read -r name; do
    [[ -v "$name" ]] || continue
    export "$name"
    result+="${result:+,}$name"
  done < <(installer_environment_names; printf '%s\n' "${FILE_ONLY_NAMES[@]:0:6}" PUSH_TOKEN_HMAC_KEY MESSAGING_RECIPIENT_HASH_KEY "${RECOVERED_KEY_NAMES[@]}")
  INSTALLER_PRESERVED_NAMES="$result"
}

# Check every setting given on the command line and collect the new ones in INSTALLER_ADDED; writes nothing.
plan_installer_environment() {
  local name value ENV_QUOTED file="${SETTINGS_FILE:-$ROOT/.env}"
  [[ -f "$file" && ! -L "$file" ]] || {
    echo "$file must be a regular file, not a link: a rewrite would replace the link and leave the file behind it unchanged. \
Put the settings themselves there, then run the command again." >&2; return 1;
  }
  [[ "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" == full ]] || {
    echo 'VPS installer accepts the full profile only.' >&2; return 1;
  }
  [[ "$(deployment_value SPACEWORKS_DEPLOYMENT_PROFILE)" != free ]] || {
    echo 'These settings are for the free profile, which this script does not run; see docs/deploy/cloud-free.md.' >&2; return 1;
  }
  INSTALLER_ADDED=()
  while IFS= read -r name; do
    env_file_has "$name" "$file" && continue
    [[ -v "$name" ]] || continue
    value="${!name}"
    [[ "$value" != *$'\n'* && "$value" != *$'\r'* ]] || {
      echo 'Installer setting contains a forbidden line break; environment retained.' >&2; return 1;
    }
    env_quote "$name" "$value" || return
    INSTALLER_ADDED+=("$name=$value")
  done < <(installer_environment_names)
}

forward_installer_environment() {
  local name file="${SETTINGS_FILE:-$ROOT/.env}" INSTALLER_ADDED
  plan_installer_environment || return
  env_settings_append "$file" ${INSTALLER_ADDED[@]+"${INSTALLER_ADDED[@]}"} || return
  # Compose gives exported shell values precedence over --env-file. Clearing the
  # allowlist prevents an ambient key from overriding the retained installed key.
  while IFS= read -r name; do unset "$name"; done < <(installer_environment_names)
  chmod 600 "$file"
}
