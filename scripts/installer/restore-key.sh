#!/usr/bin/env bash
# This server's own restore key pair. Restoring one space, restore drills and receiving a moved
# space decrypt with it, so setup makes it and an update adds it where it is missing. The private
# half is a file in root's folder <ops>/restore-key; only the containers that open archives mount
# that folder, read-only (docker-compose*.yml). An existing pair, in whole or in part, is never replaced.
RESTORE_KEY_CONTAINER_FILE=/run/spaceworks-restore-key/identity.txt

# Runs as root inside the backend image, which carries age. Prints only the public half.
restore_key_program() {
  cat <<'PROGRAM'
set -eu
umask 077
[ ! -L /ops/restore-key ] || { echo 'The restore-key folder is a link; it was not used.' >&2; exit 1; }
mkdir -p /ops/restore-key
key=/ops/restore-key/identity.txt
[ ! -L "$key" ] || { echo 'The restore key file is a link; it was not used.' >&2; exit 1; }
if [ ! -e "$key" ]; then
  rm -f "$key.new"
  # Its public-key line stays off the screen; a failure is shown (age never prints a private key here).
  said="$(age-keygen -o "$key.new" 2>&1)" || { printf 'The restore key could not be made: %s\n' "$said" >&2; exit 1; }
  sync "$key.new"
  mv "$key.new" "$key"
fi
chown 0:10001 /ops/restore-key "$key"
chmod 750 /ops/restore-key
chmod 440 "$key"
sync /ops/restore-key
age-keygen -y "$key"
PROGRAM
}

ensure_restore_key() {
  local file="$ROOT/.env" recipient identity public
  recipient="$(deployment_value TENANT_MIGRATION_AGE_RECIPIENT)" || return
  identity="$(deployment_value TENANT_MIGRATION_AGE_IDENTITY_FILE)" || return
  if [[ -n "$recipient" && -n "$identity" ]]; then
    [[ "$identity" == "${RESTORE_KEY_CONTAINER_FILE%/*}"/* ]] || printf '%s\n' \
      "The restore key settings were kept as they are. The app can read the private key only in ${RESTORE_KEY_CONTAINER_FILE%/*}:" \
      "put your key file at $OPS_HOST_DIR/restore-key/identity.txt and set TENANT_MIGRATION_AGE_IDENTITY_FILE to $RESTORE_KEY_CONTAINER_FILE." >&2
    return 0
  fi
  if [[ -n "$recipient$identity" ]]; then
    printf '%s\n' 'Only one of TENANT_MIGRATION_AGE_RECIPIENT and TENANT_MIGRATION_AGE_IDENTITY_FILE is set, so no key was made.' \
      'Restoring one space stays off until both are set. See docs/self-hosting.md.' >&2
    return 0
  fi
  public="$(restore_key_program | docker run --rm -i --network none --user 0:0 --entrypoint sh \
    -v "$OPS_HOST_DIR:/ops" "$HOST_CONFIG_IMAGE" -s)" || return
  public="${public//$'\r'/}"
  [[ "$public" =~ ^age1[0-9a-z]{58}$ ]] || { echo 'The restore key file has no usable public key.' >&2; return 1; }
  env_file_update "$file" "TENANT_MIGRATION_AGE_RECIPIENT=$public" \
    "TENANT_MIGRATION_AGE_IDENTITY_FILE=$RESTORE_KEY_CONTAINER_FILE" || return
  [[ "${1:-refresh}" == no-refresh ]] || refresh_compose_config
}
