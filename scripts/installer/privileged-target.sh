#!/usr/bin/env bash
# V side of the I/M bootstrap/migration contract. Values contain identity, no credentials.
admit_privileged_target() {
  local directory="$1" proof name oid identity argument=--active-proof
  [[ "$(deployment_value SPACEWORKS_DATABASE)" != external ]] || argument=--external-active-proof
  local command=(exec -T "$APP_SERVICE" python)
  [[ "${2:-}" != offline ]] || command=(run --rm --no-deps -T --entrypoint python "$APP_SERVICE")
  proof="$("${COMPOSE[@]}" "${command[@]}" -c \
    "$(cat "$directory/restore-database-identity.py")" "$argument")" || return
  proof="${proof//$'\r'/}"
  IFS='|' read -r name oid identity <<< "$proof"
  [[ "$name" =~ ^[A-Za-z_][A-Za-z0-9_$]{0,62}$ && "$oid" =~ ^[1-9][0-9]*$ \
     && "$identity" =~ ^[0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12}$ \
     && "$proof" == "$name|$oid|$identity" ]] || return 1
  export SPACEWORKS_PRIVILEGED_TARGET_NAME="$name"
  export SPACEWORKS_PRIVILEGED_TARGET_OID="$oid"
  export SPACEWORKS_PRIVILEGED_TARGET_UUID="$identity"
  export SPACEWORKS_PRIVILEGED_TARGET_REQUIRED=1
}
