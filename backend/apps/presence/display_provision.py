"""Provision URL-paired screens under the same capacity lock as code pairing."""

import secrets

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
from apps.makerspaces.models import Makerspace
from apps.makerspaces.secrets import decrypt_value, encrypt_value
from apps.tenant_migration.gate_runtime import tenant_write

from .models_display import DisplayScreen
from .policy import PresenceError, require_staff


def provision(actor, space, values, *, submission=None):
    """A screen created by staff with its link already issued (no code): `(row, secret)`.

    This is the Anthias path: the player's browser cannot type a pairing code, so the URL itself carries
    the screen's secret. Its digest authenticates polls; an encrypted copy is kept only so the Anthias sync
    can push the address to players. The staff API returns the address on provision and rotate only
    (L-D3); a lost address is replaced with "New address", never read back.
    """
    from .display_pairing import LIMIT_KEY, SETTING_FIELDS, clean_config, digest, require_display
    from apps.managed_hosting.extra_quotas import check_extra_quota
    with tenant_write(space.pk):
        require_staff(actor, space, settings=True)
        space = Makerspace.objects.select_for_update(no_key=True).get(pk=space.pk)
        require_display(space)
        config = clean_config(values)
        if submission is not None:
            prior = DisplayScreen.objects.filter(makerspace=space, provision_key=submission.key).first()
            if prior is not None:
                if prior.provision_payload != submission.payload:
                    raise IdempotencyKeyReused()
                if prior.revoked_at is not None or prior.provision_token_digest != prior.token_digest:
                    raise PresenceError("display_provision_link_changed", gettext("The original display address is no longer active."),
                                        status_code=409)
                return prior, decrypt_value(prior.link_secret_enc)
        secret = secrets.token_urlsafe(32)
        with transaction.atomic():
            check_extra_quota(space, LIMIT_KEY)
            row = DisplayScreen(makerspace=space, token_digest=digest(secret), code_expires_at=timezone.now(),
                                claimed_at=timezone.now(), link_secret_enc=encrypt_value(secret), panels=config.pop("panels", None) or ["here_now", "calendar", "machines"])
            for key, value in config.items():
                setattr(row, key, value)
            if submission is not None:
                row.provision_key, row.provision_payload = submission.key, submission.payload
                row.provision_token_digest = row.token_digest
            row.save()
            audit.record(actor, "presence.display_provisioned", makerspace=space, target=row,
                         meta={"panels": row.panels})
        return row, secret
