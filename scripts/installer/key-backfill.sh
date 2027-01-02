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
    check_file_only_names "$ROOT/.env" saved && check_recovered_keys "$ROOT/.env" && check_supplied_continuity_keys "$ROOT/.env"
  fi || die 'A supplied key was refused; the settings are unchanged.'
  hide_given_keys
}

# What applies the settings file. Releases 0.9.x have no apply-settings.sh: there one script makes the record of the file
# and, with "start", the next command makes the containers. The saved layer and settings choose the same Compose files.
apply_settings_command() {
  local sudo='' installed command; command="bash $(printf %q "$ROOT/scripts/apply-settings.sh")"
  if [[ ! -f "$ROOT/scripts/apply-settings.sh" ]]; then
    [[ "$(id -u)" != 0 ]] || sudo='sudo '
    installed="$(tr -d '[:space:]' < "$ROOT/.spaceworks-version" 2>/dev/null)" || true
    command="${sudo}env MAKERSPACE_BACKEND_IMAGE=${MAKERSPACE_BACKEND_IMAGE:-} MAKERSPACE_IMAGE_TAG=$installed bash $(printf %q "$ROOT/scripts/init-host-orchestration.sh")"
    if [[ ! -f "$ROOT/scripts/spaceworks-compose.sh" ]]; then  # before the host scripts
      command="${sudo}env MAKERSPACE_IMAGE_TAG=$installed docker compose --env-file $(printf %q "$ROOT/.env") -f $(printf %q "$ROOT/docker-compose.prod.yml") up -d"
    elif [[ "${1:-}" == start ]]; then
      command+=" && ${sudo}${SPACEWORKS_COMPOSE_LAYER:+env SPACEWORKS_COMPOSE_LAYER=$SPACEWORKS_COMPOSE_LAYER }bash $(printf %q "$ROOT/scripts/spaceworks-compose.sh") bundled up -d"
    fi
  fi
  printf '%s' "$command"
}

# Older releases took FILE_ONLY_NAMES from a service file too, and that value is only in the app's container, running or
# stopped. A new container would lose it, so this stops first. With "missing", another value in the file is a change that
# the operator made; without it the caller knows that the file is applied.
check_container_names() {
  local place places=("$ROOT") ids='' id values line name stored wrong='' last=''
  place="$(cd "$ROOT" && pwd -P)" || return
  [[ "$place" == "$ROOT" ]] || places+=("$place")
  for place in "${places[@]}"; do
    ids+=" $(docker ps -a -q --filter "label=com.docker.compose.project.working_dir=$place" \
      --filter label=com.docker.compose.service=backend --filter label=com.docker.compose.oneoff=False)" \
      || die 'Docker did not say whether the app has a container. Nothing was changed.'
  done
  for id in $ids; do
    values="$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$id")" \
      || die "Docker did not show the settings of the app's container. Nothing was changed."
    while IFS= read -r line; do
      name="${line%%=*}"; line="${line#*=}"; line="${line%$'\r'}"
      [[ " ${FILE_ONLY_NAMES[*]} " == *" $name "* && -n "$line" && ", $wrong," != *", $name,"* ]] || continue
      ! kms_place_unused "$name" "$ROOT/.env" "$values" || continue
      # A stored value that only Compose can read cannot be compared, and a server that runs must not stop on it.
      stored="$(deployment_value "$name" 2>/dev/null)" || continue
      [[ "${1:-}" != missing || -z "$stored" ]] || continue
      [[ "$name" != *_KEY_BROKER ]] || stored="${stored:-local}"
      [[ "$stored" != "$line" ]] || continue
      wrong+="${wrong:+, }$name"; last="$id"
    done <<< "$values"
  done
  [[ -z "$wrong" ]] || die "The app's container has another value than $ROOT/.env: $wrong. It came from a shell or a service \
file, and the app would lose it now. Put it into the settings file: docs/update-recovery.md, \"A setting that only the app \
has\", shows how to do that without showing the value; the container is $last. Nothing was changed.
If the file is right, start the app with it first, then run this command again:
  $(apply_settings_command start)"
}

# Rows in the database are locked with AWS KMS and the settings file does not say so.
refuse_local_key() {
  die "This server protects data with AWS KMS, but $ROOT/.env does not say $1_KEY_BROKER=aws_kms. No local key was made and \
nothing was changed. Put $1_KEY_BROKER=aws_kms and the $1_AWS_KMS_KEY_ID of this server into that file, then run the command again."
}

ask_key_use() {
  "${COMPOSE[@]}" exec -T backend python -c "$(cat "$(dirname "${BASH_SOURCE[0]}")/key-backfill-probe.py")"
}

plan_key_backfill() {
  SEED_PII_MASTER=0; SEED_PII_SEARCH=0
  local master search previous broker proof account=0 master_use search_use account_use INSTALLER_ADDED
  # Everything given on the command line is checked here too, before the first new key is saved.
  check_given_keys
  check_container_names missing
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
  # backfill_absent_continuity_keys makes this one afterwards.
  env_file_has ACCOUNT_PII_MASTER_KEY "$ROOT/.env" || [[ "$(account_key_broker)" != local ]] || account=1
  if [[ -z "$master" || "$SEED_PII_SEARCH" == 1 ]]; then
    proof="$(ask_key_use)" \
      || die 'Cannot prove missing encryption material is unused. Start the previous admitted backend or recover its original keys.'
  elif [[ "$account" == 1 ]]; then
    # Without an answer this one may still be new: the app's container, checked above, does not point to KMS.
    proof="$(ask_key_use 2>/dev/null)" && [[ "$proof" == *'|'*'|'* ]] || return 0
  else return 0; fi
  proof="${proof//$'\r'/}"
  [[ "$proof" =~ ^[012]\|[01](\|[01])?$ ]] || die 'Invalid encryption continuity proof.'
  IFS='|' read -r master_use search_use account_use <<< "$proof"
  [[ "$SEED_PII_MASTER" != 1 || "$master_use" != 2 ]] || refuse_local_key PII
  [[ "$account" != 1 || "$account_use" != 0 ]] || refuse_local_key ACCOUNT_PII
  if [[ -z "$master" && "$master_use" == 0 ]]; then
    die 'Local encrypted keys already exist; add the original PII_MASTER_KEY to the settings file by hand instead of generating one.'
  fi
  if [[ "$SEED_PII_SEARCH" == 1 && "$search_use" != 1 ]]; then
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
