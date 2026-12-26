"""Issue, update and void wallet passes (#132, #133): every network step is a job.

Issue: the holder asks; a `wallet_issue` job builds the pass (Apple .pkpass object or a
Google save link) and the holder downloads it. Update: reissue, revoke and design or
data changes queue a `wallet_update` job; a periodic sweep also catches renewals and
expiries by comparing each pass's content digest. A revoked card's pass is voided.
"""
from django.utils.translation import gettext
import logging
import secrets

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.servability import servable_q
from apps.operations.cloud_jobs import rotation
from apps.tenant_migration.gate_runtime import fanout_tenant_write

from ..models import CardJob, WalletPass
from ..stored_photo import keep_photo
from .content import closed_space_q, content_digest, pass_content, space_closed
from .credentials import apple_for, auth_token, configured_platforms, digest
from .prepare import pass_key

logger = logging.getLogger(__name__)
SCOPES = {"member_card": "member_cards", "programme_card": "id_programme", "event_card": "event",
          "staff_card": "staff_cards"}


def _check_platform_allowance(kind, card, platform):
    """Owner 2026-11-11: a NEW pass signed with the PLATFORM certificates counts against the space's monthly
    allowance (null = unlimited). Own-credential passes and re-requests of an existing pass are never limited."""
    from apps.managed_hosting.platform_limits import note_reached, platform_limit, platform_refusal
    from .credentials import apple_for, google_for
    space = card.makerspace
    if platform_limit(space, "platform_wallet_monthly") is None or WalletPass.objects.filter(
            **{kind: card}, platform=platform).exists():
        return
    creds = apple_for(space.pk) if platform == "apple" else google_for(space.pk)
    if creds is None or getattr(creds, "source", "") != "platform":
        return
    refusal = platform_refusal(space, "platform_wallet_monthly")
    if refusal:
        note_reached(space, "platform_wallet_monthly")
        raise ValidationError({"platform": refusal, "code": "platform_wallet_limit_reached"},
                              code="platform_wallet_limit_reached")


def request_pass(actor, kind, card, platform):
    from ..jobs import enqueue
    from ..switches import wallet_on
    with transaction.atomic():
        space = lock_makerspace(card.makerspace_id, role="write", no_key=True)
        card.makerspace = space
        if platform not in configured_platforms(space.pk) or not wallet_on(kind, space):
            raise ValidationError({"platform": gettext("Wallet passes are not available here.")})
        _check_platform_allowance(kind, card, platform)
        if not WalletPass.objects.filter(**{kind: card}, platform=platform).exists():
            from apps.managed_hosting.extra_quotas import check_extra_quota
            check_extra_quota(space, "wallet_passes")  # decision 284: only a NEW pass counts
        row, created = WalletPass.objects.get_or_create(
            **{kind: card}, platform=platform,
            defaults={"makerspace_id": card.makerspace_id, "serial": secrets.token_hex(16), "auth_token_digest": ""})
        if created:
            row.auth_token_digest = digest(auth_token(row.serial))
            creds = apple_for(card.makerspace_id) if platform == "apple" else None
            row.pass_type_id = creds.pass_type_id if creds else ""
            row.save(update_fields=["auth_token_digest", "pass_type_id"])
        job, _ = enqueue(actor, space, CardJob.Kind.WALLET_ISSUE, scope=SCOPES[kind], targets=[card.pk],
                         params={}, revision=f"{platform}:{row.serial}:{row.generation}")
        job.params = {"platform": platform, "pass_id": row.pk}
        CardJob.objects.filter(pk=job.pk).update(params=job.params)
    return row, job


@transaction.atomic
def issue_from_job(job):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(job.makerspace_id)
    space = lock_makerspace(job.makerspace_id, role="write", no_key=True)
    from ..jobs import holder_kind
    from ..storage import put_bytes
    row = WalletPass.objects.select_for_update().filter(pk=(job.params or {}).get("pass_id"), makerspace=space).first()
    if row is None:
        return False
    kind = holder_kind(job)
    card = getattr(row, kind)
    card.makerspace = space
    from ..switches import wallet_on
    if not wallet_on(kind, card.makerspace):
        return False  # decision 329: switched off after the request, so no new pass is built
    from .credentials import google_for
    creds = apple_for(space.pk) if row.platform == "apple" else google_for(space.pk)
    if getattr(creds, "source", "") == "platform":
        from apps.audit.models import AuditLog
        from apps.managed_hosting.platform_limits import platform_refusal
        # A queued row has never consumed signing capacity. Only a durable
        # successful issuance (with either credential source) earns reissue status.
        already_issued = AuditLog.objects.filter(makerspace=space, action="wallet_pass.issued",
            meta__pass_id=row.pk).exists()
        if not already_issued:
            refusal = platform_refusal(space, "platform_wallet_monthly")
            if refusal:
                raise ValidationError({"platform": refusal, "code": "platform_wallet_limit_reached"},
                                      code="platform_wallet_limit_reached")
    content = pass_content(kind, card)
    current = content_digest(content)
    if row.platform == "apple":
        prepared = getattr(job, "prepared_pass", None)  # stored by the runner with no lock held
        if prepared:
            key, current = prepared  # what the file holds; a later change is picked up by the refresh sweep
            keep_photo(key)
        else:
            from .apple import build_pkpass
            key = pass_key(job)
            put_bytes(key, build_pkpass(row, content), "application/vnd.apple.pkpass")
        job.parts = [key]
    else:
        from .google import save_link
        job.params = {**job.params, "save_url": save_link(row, content)}
        CardJob.objects.filter(pk=job.pk).update(params=job.params)
    WalletPass.objects.filter(pk=row.pk).update(last_updated_at=timezone.now(), content_digest=current)
    # `source` ("platform" when signed with the operator's certificates) is what `platform_wallet_monthly`
    # counts: only platform-signed passes, never a space's own certificates.
    audit.record(job.requested_by, "wallet_pass.issued", makerspace=job.makerspace, target=row,
                 meta={"pass_id": row.pk, "platform": row.platform, "source": getattr(creds, "source", "own")})
    return True


# Decision 329 (a): with the kind's wallet switch off, an existing pass still hears that it ended
# (voided, revoked or expired), so a revoked card never looks valid; nothing else changes on it.
ENDED = frozenset({"revoked", "expired"})


def update_allowed(kind, card, row, content):
    from apps.makerspaces.platform import feature_enabled
    from ..switches import WALLET
    return bool(row.voided_at) or content["standing"] in ENDED or feature_enabled(card.makerspace, WALLET[kind])


def refresh(kind, card):
    """Push current content to every pass of this card; voided passes get a final update."""
    content = pass_content(kind, card)
    return sum(_refresh_pass(kind, card, row, content) for row in WalletPass.objects.filter(**{kind: card}))


def _refresh_pass(kind, card, row, content, *, republish=True):
    """``republish`` False retries the devices still waiting for the version already published."""
    from .push import deliver, publish
    if not update_allowed(kind, card, row, content):
        return False
    generation = publish(row, content) if republish else row.generation
    return deliver(row, content, generation)


def enqueue_update(kind, card_id):
    from ..holders import registered
    from ..jobs import enqueue
    spec = registered().get(kind)
    card = spec.model().objects.filter(pk=card_id).first() if spec else None
    if card is None:
        return None
    job, _ = enqueue(None, card.makerspace, CardJob.Kind.WALLET_UPDATE, scope=SCOPES[kind], targets=[card_id],
                     params={}, revision=timezone.now().isoformat())
    return job


def _due_passes(now):
    """Passes the sweep may still have to tell something. A paused space's passes wait until it opens again."""
    from ..switches import live_holder_q
    from .push import backed_off_closed, backed_off_voids
    # A live pass is refreshed only while its card kind is on (#183B); with the wallet switch off only an
    # ending (revoked/expired) reaches it (decision 329). A void is delivered with the kind off too.
    pending_void = Q(last_updated_at__lt=F("voided_at"))
    retry = Q(last_push_failed_at__isnull=False)
    live = live_holder_q() & Q(voided_at__isnull=True)
    ending = Q(voided_at__isnull=False) & (pending_void | retry)
    # A closed space's passes are told once that they are void, whatever is switched on there.
    closing = pending_void | retry | Q(voided_at__isnull=True, last_updated_at__lt=F("makerspace__archived_at"))
    return WalletPass.objects.filter(
        (servable_q("makerspace") & (live | ending)) | (closed_space_q() & closing)
    ).exclude(backed_off_voids(now)).exclude(backed_off_closed(now))


def sweep_changed(*, limit=100):
    """Refresh passes whose content changed (renewals, expiry) since they were last sent. One that fails is
    logged and has its next turn after the others, so it never holds up another space."""
    refreshed, counts = 0, {"failed": 0}
    for row in rotation.batch(_due_passes(timezone.now()), "wallet-refresh", limit):
        try:
            with fanout_tenant_write(row.makerspace_id, operation="wallet_pass_refresh", counts=counts) as admitted:
                if admitted:
                    refreshed += _sweep_pass(row)
        except Exception:
            counts["failed"] += 1
            logger.exception("wallet_pass_sweep_failed", extra={"pass_id": row.pk})
    if counts["failed"] or counts.get("skipped"):
        logger.warning("wallet_pass_sweep_incomplete", extra=counts)
    return refreshed


def _sweep_pass(row):
    kind = row.holder_kind
    card = getattr(row, kind)
    content = pass_content(kind, card)
    current = content_digest(content)
    changed = bool(row.content_digest) and row.content_digest != current
    if row.voided_at or space_closed(row.makerspace):
        ended_at = row.voided_at or row.makerspace.archived_at
        return _refresh_pass(kind, card, row, content, republish=changed or row.last_updated_at < ended_at)
    if update_allowed(kind, card, row, content):
        if changed or row.last_push_failed_at:
            return _refresh_pass(kind, card, row, content, republish=changed)
        if not row.content_digest:
            WalletPass.objects.filter(pk=row.pk).update(content_digest=current)
    WalletPass.objects.filter(pk=row.pk).update(last_updated_at=timezone.now())
    return False
