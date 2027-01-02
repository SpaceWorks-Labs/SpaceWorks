#!/usr/bin/env bash
# Sourced by setup.sh; prepares root-owned host orchestration state.
HOST_ORCHESTRATION_SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HOST_ORCHESTRATION_SCRIPTS/compose-deployment.sh"
source "$HOST_ORCHESTRATION_SCRIPTS/spaceworks-repository.sh"

record_compose_config() {
  local action=record-config stdin=()
  if [[ "$1" == initialize-pointer ]]; then
    action="$1"; shift
    stdin=(-i)
  fi
  local record="$1"; shift
  local layer="${record#compose-topology}" file
  layer="${layer%.json}"; layer="${layer#-}"; layer="${layer:-none}"
  local COMPOSE_FILES=() recovery_mounts=()
  source "$HOST_ORCHESTRATION_SCRIPTS/compose-deployment.sh" || return
  if [[ -n "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" ]]; then
    recovery_mounts=(-v "$SPACEWORKS_RECOVERY_CODE_ROOT/docker:/repo/docker:ro"
      -v "$SPACEWORKS_RECOVERY_CODE_ROOT/docker-compose.prod.yml:/repo/docker-compose.prod.yml:ro"
      -v "$SPACEWORKS_RECOVERY_CODE_ROOT/docker-compose.scanner.yml:/repo/docker-compose.scanner.yml:ro"
      -v "$HOST_ORCHESTRATION_SCRIPTS:/repo/scripts:ro")
  fi
  append_deployment_layers "$layer" /repo || return
  for file in "${COMPOSE_FILES[@]}"; do set -- "$@" --compose-file "$file"; done
  record="${record%.json}${DEPLOYMENT_SUFFIX}.json"
  # The bootstrap record also marks the presence of records for host rollback.
  [[ "$action" != initialize-pointer ]] || record=compose-topology.json
  docker run --rm "${stdin[@]}" --user 0:0 --entrypoint python \
    -v "$ROOT:/repo:ro" -v "$OPS_HOST_DIR:/ops" "${recovery_mounts[@]}" "$HOST_CONFIG_IMAGE" \
    /repo/scripts/configure-compose-wrapper.py "$action" \
    --topology bundled --static-env /repo/.env \
    --pointer /ops/database-pointer.env --record "/ops/$record" \
    --compose-file /repo/docker-compose.prod.yml --reader-gid "$(id -g)" "$@"
}

refresh_compose_config() {
  local tunnel
  # Save the new organisation name here, where the digest below covers it at once. Recovery runs
  # as root in a folder of another account and leaves the file as it is.
  [[ -n "${SPACEWORKS_RECOVERY_CODE_ROOT:-}" ]] || migrate_renamed_release_owner || return
  tunnel="$(deployment_value SPACEWORKS_TUNNEL)"
  if [[ "$tunnel" != cloudflare ]]; then
    record_compose_config compose-topology.json || return
    record_compose_config compose-topology-build.json \
      --compose-file /repo/docker/compose.build.yml || return
  fi
  record_compose_config compose-topology-tls.json \
    --compose-file /repo/docker/compose.tls.yml || return
  record_compose_config compose-topology-build-tls.json \
    --compose-file /repo/docker/compose.build.yml \
    --compose-file /repo/docker/compose.tls.yml || return
  [[ "$tunnel" != cloudflare ]] || return 0
  record_compose_config compose-topology-saas.json \
    --compose-file /repo/docker/compose.saas.yml || return
  record_compose_config compose-topology-build-saas.json \
    --compose-file /repo/docker/compose.build.yml \
    --compose-file /repo/docker/compose.saas.yml
}

prepare_compose_wrapper() {
  local host_gid
  host_gid="$(id -g)"
  source "$ROOT/scripts/installer/host-paths.sh"
  resolve_host_paths || return
  export OPS_HOST_DIR
  export HOST_CONFIG_IMAGE
  if [[ "${SPACEWORKS_HOST_CONFIG_BUILD:-1}" == "1" ]]; then
    docker build -q -t "$HOST_CONFIG_IMAGE" "$ROOT/backend" >/dev/null
  elif [[ "${1:-}" != --image-pulled ]]; then
    docker pull "$HOST_CONFIG_IMAGE" >/dev/null
  fi
  docker run --rm --user 0:0 --entrypoint sh \
    -v "$OPS_HOST_DIR:/ops" "$HOST_CONFIG_IMAGE" -c \
    "mkdir -p /ops/work && chown 10001:10001 /ops/work && chmod 700 /ops/work && touch /ops/operation.lock && chown 0:0 /ops/operation.lock && chmod 666 /ops/operation.lock && chown 0:$host_gid /ops && chmod 750 /ops"
  source "$ROOT/scripts/installer/setup-lock.sh"
  lock_setup_operation || return
  if ! docker run --rm --user 0:0 --entrypoint test \
    -v "$OPS_HOST_DIR:/ops" "$HOST_CONFIG_IMAGE" -f /ops/database-pointer.env; then
    local topology=(compose-topology.json)
    if [[ "$(deployment_value SPACEWORKS_TUNNEL)" == cloudflare ]]; then
      topology=(compose-topology-tls.json --compose-file /repo/docker/compose.tls.yml)
    fi
    docker run --rm --user 0:0 --entrypoint python \
      -v "$ROOT:/repo:ro" "$HOST_CONFIG_IMAGE" \
      /repo/scripts/bundled-database-url.py /repo/.env | \
      record_compose_config initialize-pointer "${topology[@]}"
  fi
  refresh_compose_config
  HOST_STATE_DIR="${SPACEWORKS_HOST_STATE_DIR:-/var/lib/spaceworks/host}"
  docker run --rm --user 0:0 --entrypoint python \
    -v "$ROOT:/repo:ro" -v "$HOST_STATE_DIR:/state" "$HOST_CONFIG_IMAGE" \
    /repo/scripts/host-capability.py init-keys --state-dir /state
}

install_producer_capability() {
  HOST_STATE_DIR="${SPACEWORKS_HOST_STATE_DIR:-/var/lib/spaceworks/host}"
  grep -E '^BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY=' "$ROOT/.env" | \
    docker run --rm -i --user 0:0 --entrypoint python \
    -v "$ROOT/scripts:/installed-scripts:ro" \
    -v "$HOST_STATE_DIR:/state" "$HOST_CONFIG_IMAGE" \
    /app/scripts/install_producer_capability.py \
    --marker /state/public/producer-capability.json \
    --scripts-dir /installed-scripts --entrypoint /app/scripts/spaceworks_entrypoint.py \
    --migrations-dir /app/apps
}

configure_setup_instance() {
  SETUP_MFA_ENABLED="${SETUP_MFA_ENABLED:-Y}" SETUP_SOCIAL_PROVIDERS="${SETUP_SOCIAL_PROVIDERS:-google}" \
  SETUP_SUPERADMIN_PASSWORD_GENERATED="${GEN_PASS:-0}" \
  SETUP_SUPERADMIN_PASSWORD="$ADMINPASS" SETUP_SUPERADMIN_USERNAME="$ADMINUSER" \
  SETUP_SUPERADMIN_EMAIL="$ADMINEMAIL" SETUP_MAKERSPACE_NAME="$MSNAME" SETUP_MAKERSPACE_SLUG="$MS_SUBDOMAIN" \
  ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T -e SETUP_SUPERADMIN_PASSWORD -e SETUP_SUPERADMIN_USERNAME \
    -e SETUP_SUPERADMIN_EMAIL -e SETUP_MAKERSPACE_NAME -e SETUP_MAKERSPACE_SLUG \
    -e SETUP_MFA_ENABLED -e SETUP_SOCIAL_PROVIDERS -e SETUP_SUPERADMIN_PASSWORD_GENERATED \
    backend --role management python manage.py setup_instance --organization-name "${ORG_NAME:-}"
}

# Decision 949: the hybrid "Sign-in" answer seeds a DISABLED Supabase/Firebase provider row. Public
# identifiers only; idempotent, so a retried setup changes nothing.
configure_setup_identity_provider() {
  local word; word="$(signin_provider_word "${SIGNIN_CHOICE:-1}")"
  [[ -n "$word" ]] || return 0
  IDENTITY_PROVIDER="$word" SUPABASE_URL="${SUPABASE_URL:-}" FIREBASE_PROJECT_ID="${FIREBASE_PROJECT_ID:-}" \
  FIREBASE_WEB_API_KEY="${FIREBASE_WEB_API_KEY:-}" FIREBASE_AUTH_DOMAIN="${FIREBASE_AUTH_DOMAIN:-}" \
  ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T -e IDENTITY_PROVIDER -e SUPABASE_URL -e FIREBASE_PROJECT_ID \
    -e FIREBASE_WEB_API_KEY -e FIREBASE_AUTH_DOMAIN \
    backend --role management python manage.py add_identity_provider --from-env
}

configure_setup_stripe() {
  SETUP_STRIPE_SECRET_KEY="$STRIPE_SECRET_KEY" \
  SETUP_STRIPE_WEBHOOK_SECRET="$STRIPE_WEBHOOK_SECRET" \
  SETUP_STRIPE_DEFAULT_CURRENCY="$STRIPE_DEFAULT_CURRENCY" SETUP_SUPERADMIN_USERNAME="$ADMINUSER" \
  SETUP_MAKERSPACE_NAME="$MSNAME" \
  SETUP_MAKERSPACE_SLUG="$MS_SUBDOMAIN" \
  ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T \
    -e SETUP_STRIPE_SECRET_KEY -e SETUP_STRIPE_WEBHOOK_SECRET \
    -e SETUP_STRIPE_DEFAULT_CURRENCY -e SETUP_SUPERADMIN_USERNAME -e SETUP_MAKERSPACE_NAME -e SETUP_MAKERSPACE_SLUG \
    backend --role management python manage.py shell -c '
import os
from django.utils.text import slugify
from apps.makerspaces.models import Makerspace
from apps.payments.models import MakerspacePaymentSettings
makerspace = Makerspace.objects.get(slug=os.environ["SETUP_MAKERSPACE_SLUG"] or slugify(os.environ["SETUP_MAKERSPACE_NAME"]))
settings = MakerspacePaymentSettings.for_makerspace(makerspace)
from django.contrib.auth import get_user_model
from apps.tenant_migration.gate_runtime import tenant_write
from apps.accounts import rbac
from apps.admin_api.permissions import require_action
from apps.admin_api.serializers_payments import MakerspacePaymentSettingsSerializer
from apps.audit.services import record
values = {"stripe_secret_key": os.environ["SETUP_STRIPE_SECRET_KEY"],
          "stripe_webhook_secret": os.environ["SETUP_STRIPE_WEBHOOK_SECRET"],
          "default_currency": os.environ["SETUP_STRIPE_DEFAULT_CURRENCY"]}
actor = get_user_model().objects.get(username=os.environ["SETUP_SUPERADMIN_USERNAME"])
with tenant_write(makerspace.pk):
    require_action(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk)
    serializer = MakerspacePaymentSettingsSerializer(settings, data=values, partial=True)
    serializer.is_valid(raise_exception=True)
    updated = serializer.save()
    record(actor, "payments.settings_updated", makerspace=makerspace, target=updated,
           meta={"fields": sorted(values)})
'
}

configure_setup_domain() {
  # API-only with no website elsewhere has no frontend domain to record; only a hosted
  # platform provisions a subdomain without one.
  [[ "$HOSTING_MODEL" == 3 || ( "$RUN_FRONTEND" == 2 && -n "${SITE_ORIGINS:-}" ) ]] || return 0
  SETUP_MAKERSPACE_NAME="$MSNAME" SETUP_MAKERSPACE_SLUG="$MS_SUBDOMAIN" \
  SETUP_SITE_ORIGINS="$SITE_ORIGINS" \
  ${COMPOSE[@]+"${COMPOSE[@]}"} run --rm --no-deps -T \
    -e SETUP_MAKERSPACE_NAME -e SETUP_MAKERSPACE_SLUG -e SETUP_SITE_ORIGINS \
    backend --role management python manage.py shell -c '
import os
from urllib.parse import urlsplit
from django.utils.text import slugify
from django.db import transaction
from django.utils import timezone
from apps.audit.services import record
from apps.makerspaces.models import Makerspace
from apps.makerspaces.provisioning import provision_subdomain
slug = os.environ["SETUP_MAKERSPACE_SLUG"] or slugify(os.environ["SETUP_MAKERSPACE_NAME"])
origins = os.environ["SETUP_SITE_ORIGINS"].split(",") if os.environ["SETUP_SITE_ORIGINS"] else []
with transaction.atomic():
    space = Makerspace.objects.select_for_update().get(slug=slug)
    if origins:
        # The server operator supplies the initial trusted staff origin explicitly.
        space.frontend_domain = urlsplit(origins[0]).hostname
        space.frontend_domain_status = Makerspace.DomainStatus.VERIFIED
        space.domain_verified_at = timezone.now()
        space.frontend_domain_changed_at = timezone.now()
        space.cors_allowed_origins = origins
        space.save()
        record(space.created_by, "makerspace.installer_frontend_configured", makerspace=space, target=space)
    else:
        provision_subdomain(space, slug, space.created_by)
'
}
