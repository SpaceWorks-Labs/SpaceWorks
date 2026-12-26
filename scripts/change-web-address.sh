#!/usr/bin/env bash
# Ask for a new web address and apply it with apply-settings.sh (persona-fx-backup F9).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$ROOT"
export SPACEWORKS_UPDATE_INSTALL_DIR="$ROOT" SPACEWORKS_STATIC_ENV_FILE="$ROOT/.env"
unset STATIC_ENV
source "$SCRIPT_DIR/install-owner.sh"
require_install_owner "$SCRIPT_DIR/change-web-address.sh" "$@"
refuse() { printf '[Space Works web address] ERROR: %s\n' "$*" >&2; exit 64; }
[[ -f .env ]] || refuse 'This directory is not an installation (.env is missing).'
source "$SCRIPT_DIR/compose-deployment.sh"
source "$SCRIPT_DIR/setup-question-input.sh"
{ exec 3</dev/tty; } 2>/dev/null \
  || refuse 'This question needs a terminal. Use bash scripts/apply-settings.sh --domain <name> [--tls-email <address>] instead.'
echo "Current web address: $(deployment_value PUBLIC_APP_BASE_URL)"
echo 'Before you go on, point the new name (and files.<name>, when files are stored on this server) at this server.'
question DOMAIN 'New web address, for example tools.example.org' '' domain
arguments=(--domain "$DOMAIN")
if [[ -z "$(deployment_value TLS_EMAIL)" ]]; then
  question TLS_EMAIL 'E-mail address for the HTTPS certificate' '' email
  arguments+=(--tls-email "$TLS_EMAIL")
fi
echo 'What changes for people: they sign in again at the new address. A passkey belongs to the old address, so they'
echo 'sign in with their password and add a passkey again. Update the callback address at Google or other sign-in providers.'
echo 'Printed QR codes, cards and certificates, station codes and links in sent mails keep the old address. Keep the old'
echo 'name and let it forward to the new one, or print them again.'
question CONFIRM 'Apply now? Services restart briefly; the database is not touched.' Y choices:Y,y,yes,YES,N,n,no,NO
if [[ ! "$CONFIRM" =~ ^[Yy] ]]; then echo 'Nothing changed.'; exit 0; fi
exec 3<&-
exec bash "$ROOT/scripts/apply-settings.sh" "${arguments[@]}"
