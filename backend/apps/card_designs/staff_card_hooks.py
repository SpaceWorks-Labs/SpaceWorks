"""Staff-card lifecycle hooks called from the staff role services (O-B4 part 2).

Each runs in a SAVEPOINT and swallows every error: a card problem is logged and audited, and never undoes or
blocks the staff change that triggered it (roles granted/changed, row revoked, account restricted).
"""
import logging

from django.core.cache import cache
from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.audit import services as audit
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.platform import feature_enabled

from .models_staff_cards import StaffCard
from .staff_card_roles import role_slugs
from .switches import STAFF_CARDS_AUTO, staff_cards_on

logger = logging.getLogger(__name__)


def after_roles_changed(actor, membership):
    """Roles written for a membership: auto-issue on a fresh grant, reissue (same number) when the set changed."""
    if membership is None or membership.track != MakerspaceMembership.Track.STAFF:
        return None
    try:
        with transaction.atomic():
            space = lock_makerspace(membership.makerspace_id, role="write", no_key=True)
            if not staff_cards_on(space):
                return None
            from . import staff_card_services as services
            card = services.live_card(membership)
            if card is None:
                return services.auto_issue(membership) if feature_enabled(space, STAFF_CARDS_AUTO) else None
            if sorted(card.roles or []) != sorted(role_slugs(membership)):
                return services.reissue_locked(actor, card, reason="roles_changed")
    except Exception:
        logger.exception("staff_card_after_roles_changed_failed",
                         extra={"membership_id": membership.pk})
        try:
            with transaction.atomic():
                audit.record(actor, "staff_card.roles_sync_failed", makerspace=membership.makerspace, target=membership,
                             meta={"membership_id": membership.pk})
        except Exception:
            logger.exception("staff_card_roles_sync_audit_failed", extra={"membership_id": membership.pk})
    return None


def after_access_ended(actor, membership, *, reason="staff_access_ended"):
    """A staff row was revoked (or its account disabled): revoke its live card(s). Runs whether or not the switch is on."""
    _revoke_cards(actor, reason, membership=membership)


def after_user_access_changed(actor, user):
    """An account was restricted or suspended: every live staff card of the person is revoked (audited)."""
    if user.access_status == "active":
        return
    _revoke_cards(actor, "account_restricted", membership__user=user)


def _revoke_cards(actor, reason, **filters):
    try:
        with transaction.atomic():
            rows = StaffCard.objects.filter(revoked_at__isnull=True, **filters).select_related("makerspace").order_by("pk")
            for card in rows:
                _revoke_or_audit(actor, card, reason=reason)
    except Exception:
        logger.exception("staff_card_revocation_lookup_failed", extra={"reason": reason})


def _revoke_or_audit(actor, card, *, reason):
    from .staff_card_services import revoke_locked

    try:
        with transaction.atomic():
            revoke_locked(actor, card, reason=reason)
    except Exception:
        logger.exception("staff_card_revoke_failed", extra={"card_id": card.pk, "reason": reason})
        try:
            with transaction.atomic():
                audit.record(actor, "staff_card.revoke_failed", makerspace=card.makerspace, target=card,
                             meta={"reason": reason})
        except Exception:
            logger.exception("staff_card_revoke_audit_failed", extra={"card_id": card.pk})


def retry_staff_card_revocations(*, limit=25):
    """Recover live rows that lost standing or whose access hook failed, even if access was restored later."""
    from apps.operations.cloud_jobs import bounded
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    failed = AuditLog.objects.filter(action="staff_card.revoke_failed", target_type=StaffCard._meta.label_lower,
        target_id=Cast(OuterRef("pk"), CharField()), makerspace_id=OuterRef("makerspace_id"))
    valid = Q(membership__isnull=False, membership__status="active", membership__track="staff",
              membership__user__is_active=True, membership__user__access_status="active")
    pending = rbac.scope_for_scheduled_work(StaffCard.objects.filter(revoked_at__isnull=True)).filter(~valid | Exists(failed))
    cursor_key = "staff-card-revocation-sweep-cursor"
    after = cache.get(cursor_key, 0)
    # The audit and live rows are the durable work. The cursor only keeps a failing page from starving later cards.
    page = list(pending.filter(pk__gt=after).order_by("pk").values_list("pk", "makerspace_id")[:bounded.rows(limit)])
    if not page and after:
        cache.delete(cursor_key)
        return
    counts = {"skipped": 0}
    for card_id, space_id in bounded.items(page):
        with (keep_going("staff_card.retry_revocation", card_id=card_id),
              fanout_tenant_write(space_id, operation="staff_card.retry_revocation", counts=counts) as allowed):
            if allowed:
                with transaction.atomic():
                    lock_makerspaces((space_id,), role="write")
                    card = pending.select_for_update(of=("self",)).select_related("makerspace").filter(
                        pk=card_id, makerspace_id=space_id).first()
                    if card is not None:
                        _revoke_or_audit(None, card, reason="access_revocation_retry")
        cache.set(cursor_key, card_id, timeout=None)
