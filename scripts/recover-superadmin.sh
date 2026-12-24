#!/usr/bin/env bash
# Let a superadmin who lost the authenticator and the recovery codes sign in again (decision 2289).
set +x
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
[[ "${1:-}" != -h && "${1:-}" != --help ]] || { echo 'usage: scripts/recover-superadmin.sh <username> [--yes]'; exit 0; }
[[ $# -ge 1 && $# -le 2 && "$1" != -* && "${2:---yes}" == --yes ]] || { echo 'usage: scripts/recover-superadmin.sh <username> [--yes]' >&2; exit 64; }
source "$ROOT/scripts/install-owner.sh"
require_install_owner "$ROOT/scripts/recover-superadmin.sh" "$@"
COMPOSE=("$ROOT/scripts/spaceworks-compose.sh" bundled)
source "$ROOT/scripts/compose-deployment.sh"
deployment_services
terminal=(-T); [[ ! -t 0 ]] || terminal=()
exec "${COMPOSE[@]}" run --rm --no-deps ${terminal[@]+"${terminal[@]}"} "$APP_SERVICE" --role management python manage.py recover_superadmin "$@"
