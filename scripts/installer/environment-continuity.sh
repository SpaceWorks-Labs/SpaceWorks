#!/usr/bin/env bash
# Append explicitly supplied settings only. The installed dotenv remains authoritative.
# Never invent account/event key material or replace an existing (even empty) value.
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

# NAME as it was given, else what the command after it makes.
given_or_new() { local name="$1"; shift; if [[ -n "${!name:-}" ]]; then printf '%s' "${!name}"; else "$@"; fi; }

refuse_other_stored_key() {
  die "$1: $2 already holds another value than the one you gave. Nothing was changed, because data may be saved \
under the stored key. To keep the stored key, run the command again without $1. To use yours, first make sure that \
the app never ran with the stored key, then replace it in that file by hand."
}

refuse_unknown_key() {
  die "$1: $2 does not hold this key, and an existing server is not given one here. Nothing was changed. Run the \
command again without $1. If the data of this server needs it, first add it to that file by hand."
}

check_key_form() {
  local ENV_QUOTED ring='[[:space:]]*"[1-9][0-9]*"[[:space:]]*:[[:space:]]*"[A-Za-z0-9+/]{43}="[[:space:]]*'
  case "$1" in
    EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY) [[ "$2" =~ ^[A-Za-z0-9+/]{43}=$ ]] ;;
    EVENT_REGISTRATION_CREDENTIAL_KEYS) [[ "$2" =~ ^\{$ring(,$ring)*\}$ ]] ;;
    API_CLIENT_ENC_KEY|AUDIT_MAC_MASTER_KEY|PII_MASTER_KEY|PII_MASTER_KEY_PREVIOUS|ACCOUNT_PII_MASTER_KEY|ACCOUNT_PII_MASTER_KEY_PREVIOUS)
      [[ "$2" =~ ^[A-Za-z0-9_-]{43}=$ ]] ;;
    PII_SEARCH_HASH_KEY) [[ "$2" =~ ^[A-Za-z0-9_-]{43}=?$ ]] ;;
    EVENT_STATION_PIN_PEPPER) (( ${#2} >= 32 )) ;;
  esac || die "$1 is not a complete key. Copy the whole value from your saved settings, without the quotes around it. Nothing was changed."
  [[ "$2" != *\\* ]] || die "$1 contains a backslash; a restore could not put it back. Nothing was changed."
  env_quote "$1" "$2" || die "$1 cannot be written to the settings file. Nothing was changed."
}

# Without FILE: a new server, which takes every key in the right form. FILE is never given another key.
check_recovered_keys() {
  local file="${1:-}" name stored search
  for name in "${RECOVERED_KEY_NAMES[@]}"; do
    [[ -n "${!name:-}" ]] || continue
    if [[ -n "$file" ]]; then
      stored="$(env_file_value "$name" "$file")" || return
      [[ "$stored" != "${!name}" ]] || continue
      [[ -z "$stored" ]] || refuse_other_stored_key "$name" "$file"
      # These two are added by apply_key_backfill, once it is proven that no data needs another one.
      [[ "$name" == PII_MASTER_KEY || "$name" == PII_SEARCH_HASH_KEY ]] || refuse_unknown_key "$name" "$file"
    fi
    check_key_form "$name" "${!name}"
  done
  # An ordinary setting (forward_installer_environment) that data depends on too.
  name=ACCOUNT_PII_MASTER_KEY_PREVIOUS
  if [[ -n "${!name:-}" ]]; then
    if [[ -n "$file" ]] && env_file_has "$name" "$file"; then
      stored="$(env_file_value "$name" "$file")" || return
      [[ "$stored" == "${!name}" ]] || refuse_other_stored_key "$name" "$file"
    else
      check_key_form "$name" "${!name}"
    fi
  fi
  search="${PII_SEARCH_HASH_KEY:-}"
  [[ -z "${PII_MASTER_KEY:-}" || "${PII_MASTER_KEY%=}" != "${search%=}" ]] \
    || die 'PII_MASTER_KEY and PII_SEARCH_HASH_KEY must be two different keys. Nothing was changed.'
}

# The version says which key of EVENT_REGISTRATION_CREDENTIAL_KEYS is in use, so both must fit together.
check_key_ring_version() {
  local file="$1" ring="${EVENT_REGISTRATION_CREDENTIAL_KEYS:-}" name=EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION
  local given="${EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION:-}" stored version
  [[ -n "$ring$given" ]] || return 0
  stored="$(env_file_value "$name" "$file")" || return
  [[ -z "$given" || "$given" == "$stored" ]] || ! env_file_has "$name" "$file" || refuse_other_stored_key "$name" "$file"
  [[ -n "$ring" ]] || ring="$(env_file_value EVENT_REGISTRATION_CREDENTIAL_KEYS "$file")" || return
  version="${given:-${stored:-1}}"
  [[ -n "$ring" || "$version" != 1 ]] || return 0
  [[ "$version" =~ ^[1-9][0-9]*$ && "$ring" =~ \"$version\"[[:space:]]*: ]] || die "$name must be the number of a key \
in EVENT_REGISTRATION_CREDENTIAL_KEYS. Give both values from the same saved settings. Nothing was changed."
}

# FILE belongs to a server that is given no key at all here (the free profile): each given one must be the stored one.
check_only_stored_keys() {
  local file="$1" name stored
  for name in "${RECOVERED_KEY_NAMES[@]}" "${CONTINUITY_KEY_NAMES[@]}" ACCOUNT_PII_MASTER_KEY_PREVIOUS \
    EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION; do
    [[ -n "${!name:-}" ]] || continue
    stored="$(env_file_value "$name" "$file")" || return
    [[ "$stored" != "${!name}" ]] || continue
    [[ -n "$stored" ]] || refuse_unknown_key "$name" "$file"
    refuse_other_stored_key "$name" "$file"
  done
}

# The keys a new server never makes itself: only written when they were given.
write_given_older_keys() {
  local name
  for name in SECRET_KEY_FALLBACKS PII_MASTER_KEY_PREVIOUS MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS HMAC_SECRET CRON_SECRET \
    ACCOUNT_PII_MASTER_KEY_PREVIOUS; do
    [[ -z "${!name:-}" ]] || env_file_has "$name" "$SETTINGS_FILE" || env_setting "$name" "${!name}"
  done
}

preserve_installer_environment() {
  local name result=''
  while IFS= read -r name; do
    [[ -v "$name" ]] || continue
    export "$name"
    result+="${result:+,}$name"
  done < <(installer_environment_names; printf '%s\n' PUSH_TOKEN_HMAC_KEY MESSAGING_RECIPIENT_HASH_KEY "${RECOVERED_KEY_NAMES[@]}")
  INSTALLER_PRESERVED_NAMES="$result"
}

# Check every setting given on the command line and collect the new ones in INSTALLER_ADDED; writes nothing.
plan_installer_environment() {
  local name value ENV_QUOTED file="${SETTINGS_FILE:-$ROOT/.env}"
  [[ -f "$file" && ! -L "$file" ]] || return 1
  [[ "${SPACEWORKS_DEPLOYMENT_PROFILE:-full}" == full ]] || {
    echo 'VPS installer accepts the full profile only.' >&2; return 1;
  }
  [[ "$(deployment_value SPACEWORKS_DEPLOYMENT_PROFILE)" != free ]] || return 1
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
