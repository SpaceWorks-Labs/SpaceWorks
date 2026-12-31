#!/usr/bin/env bash
# Plan with the old admitted backend before files/env change. Apply under the
# operation lock and the caller's exact configuration snapshot/rollback boundary.

# This script still knows the keys that it was given, but nothing that it starts does. An empty one was not given.
hide_given_keys() {
  local name
  # An update still uses the wrapper of the old release at first, which knows nothing of FILE_ONLY_NAMES. Hidden, not
  # dropped: plan_installer_environment still saves the two ACCOUNT_ ones where the file has none.
  for name in "${SAVED_KEY_NAMES[@]}" "${FILE_ONLY_NAMES[@]}"; do
    if [[ -n "${!name:-}" ]]; then export -n "$name"; else unset "$name"; fi
  done
}

# For the updater of another release, which this one starts to go on in its place.
pass_given_keys() {
  local name
  for name in "${SAVED_KEY_NAMES[@]}" ACCOUNT_PII_KEY_BROKER ACCOUNT_PII_AWS_KMS_KEY_ID; do [[ -z "${!name:-}" ]] || export "$name"; done
}

# Called right after the lock, before anything starts. A rollback and a change of modules add no key.
check_given_keys() {
  source "$(dirname "${BASH_SOURCE[0]}")/../setup-write-environment.sh"
  if [[ "${RELEASE_ROLLBACK:-0}" == 1 || "${MODULE_ONLY:-0}" == 1 ]]; then
    check_only_stored_keys "$ROOT/.env"
  else
    check_recovered_keys "$ROOT/.env" && check_supplied_continuity_keys "$ROOT/.env"
  fi || die 'A supplied key was refused; the settings are unchanged.'
  hide_given_keys
}

plan_key_backfill() {
  SEED_PII_MASTER=0; SEED_PII_SEARCH=0
  local master search previous broker proof INSTALLER_ADDED
  # Everything given on the command line is checked here too, before the first new key is saved.
  check_given_keys
  plan_installer_environment || die 'A supplied setting was refused; the settings are unchanged.'
  master="$(deployment_value PII_MASTER_KEY)"
  search="$(deployment_value PII_SEARCH_HASH_KEY)"
  previous="$(deployment_value PII_MASTER_KEY_PREVIOUS)"
  # A given key stands in for a missing one: it must not equal the other key that is stored.
  PII_MASTER_KEY="${master:-${PII_MASTER_KEY:-}}" PII_MASTER_KEY_PREVIOUS="$previous" \
    PII_SEARCH_HASH_KEY="${search:-${PII_SEARCH_HASH_KEY:-}}" \
    python3 "$(dirname "${BASH_SOURCE[0]}")/key-format.py" || die 'Existing encryption material failed validation.'
  broker="$(deployment_value PII_KEY_BROKER)"; broker="${broker:-local}"
  [[ -n "$master" || "$broker" != local ]] || SEED_PII_MASTER=1
  [[ -n "$master" || "$SEED_PII_MASTER" == 1 || -z "${PII_MASTER_KEY:-}" ]] || refuse_unknown_key PII_MASTER_KEY "$ROOT/.env"
  [[ -n "$search" ]] || SEED_PII_SEARCH=1
  [[ -z "$master" || "$SEED_PII_SEARCH" == 1 ]] || return 0
  proof="$("${COMPOSE[@]}" exec -T backend python -c \
    "$(cat "$(dirname "${BASH_SOURCE[0]}")/key-backfill-probe.py")")" || \
    die 'Cannot prove missing encryption material is unused. Start the previous admitted backend or recover its original keys.'
  proof="${proof//$'\r'/}"
  [[ "$proof" =~ ^[01]\|[01]$ ]] || die 'Invalid encryption continuity proof.'
  if [[ -z "$master" && "${proof%%|*}" != 1 ]]; then
    die 'Local encrypted keys already exist; add the original PII_MASTER_KEY to the settings file by hand instead of generating one.'
  fi
  if [[ "$SEED_PII_SEARCH" == 1 && "${proof##*|}" != 1 ]]; then
    die 'Search-key generations already exist; add the original PII_SEARCH_HASH_KEY to the settings file by hand instead of replacing it.'
  fi
}

apply_key_backfill() {
  local changes=() master='' search=''
  if [[ "${SEED_PII_MASTER:-0}" == 1 || "${SEED_PII_SEARCH:-0}" == 1 ]]; then
    # Empty legacy declarations are removed only after the read-only unused proof.
    [[ "${SEED_PII_MASTER:-0}" != 1 ]] || { master="$(given_or_new PII_MASTER_KEY fernet_key)" && changes+=("PII_MASTER_KEY=$master"); } || return
    [[ "${SEED_PII_SEARCH:-0}" != 1 ]] || { search="$(given_or_new PII_SEARCH_HASH_KEY fernet_key)" && changes+=("PII_SEARCH_HASH_KEY=$search"); } || return
    env_file_update "$ROOT/.env" "${changes[@]}" && chmod 600 "$ROOT/.env" || return
  fi
}
