"""Issue, reissue, revoke, redact and resolve member ID cards.

Every mutation is audited and every lookup writes an immutable `QrScanEvent` with the
`member_lookup` context. Authority is by ACTION (`MANAGE_MEMBER_CARDS` / `SCAN_MEMBER_CARDS`),
never by role name, and a card never resolves through the generic inventory scanner.
"""

from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace, lock_related_makerspaces, lock_makerspaces
from apps.accounts.account_kind_guards import require_member_account
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.pii_presentation import pii_visible
from apps.audit import services as audit
from apps.boxes.models import QrCode, QrScanEvent
from apps.boxes.services import revoke_qr_code
from apps.makerspaces import member_card_storage
from apps.makerspaces.guards import require_module_locked
from apps.makerspaces.member_unit_scope import require_member_in_scope, require_user_in_scope
from apps.makerspaces.models import MakerspaceMembership, MemberCard
from apps.makerspaces.models_member_cards import MEMBER_REVOKE_REASONS

REISSUE_REASONS = ("lost", "stolen", "damaged", "renewed")


def _require(actor, action, makerspace_id):
    if not rbac.can(actor, action, makerspace_id):
        raise PermissionDenied()


def active_qr(card):
    return QrCode.objects.filter(
        makerspace_id=card.makerspace_id,
        target_type=QrCode.TargetType.MEMBER_CARD,
        target_id=card.pk,
        status=QrCode.Status.ACTIVE,
    ).first()


def _number_text(membership):
    """The printed number from the space's numbering scheme (switch `membership.card_numbering`), or ""."""
    from apps.card_designs import numbering
    from apps.card_designs.switches import CARD_NUMBERING
    from apps.makerspaces.membership_titles import primary_title
    from apps.makerspaces.platform import feature_enabled
    if not feature_enabled(membership.makerspace, CARD_NUMBERING):
        return ""
    title = primary_title(membership)
    scheme = numbering.scheme_for(membership.makerspace_id, title.pk if title else None)
    return numbering.next_number(membership, scheme) if scheme else ""


def _show_name_default(makerspace_id):
    """Decision 290: the card starts with the holder's name on the public check page; the holder may hide it."""
    from apps.makerspaces.models import MemberCardSettings
    value = MemberCardSettings.objects.filter(makerspace_id=makerspace_id).values_list(
        "verify_show_name", flat=True).first()
    return bool(value)


def _next_card_number(makerspace_id):
    current = MemberCard.objects.filter(makerspace_id=makerspace_id).aggregate(
        top=Max("card_number")
    )["top"]
    return (current or 0) + 1


@transaction.atomic
def issue_card(actor, membership, *, printed_name=""):
    require_member_account(membership.user)
    _require(actor, rbac.Action.MANAGE_MEMBER_CARDS, membership.makerspace_id)
    require_module_locked(membership.makerspace_id, "membership")
    membership = lock_related_makerspaces(
        MakerspaceMembership.objects.select_related('makerspace')
        .filter(pk=membership.pk, makerspace_id=membership.makerspace_id), role="write",
        no_key=True,
    ).select_for_update(of=('self',)).get()
    require_member_in_scope(actor, membership, rbac.Action.MANAGE_MEMBER_CARDS)
    from apps.managed_hosting.extra_quotas import check_extra_quota
    check_extra_quota(membership.makerspace, "member_cards_issued_monthly")  # decision 284: typed 409 on manual issue
    if membership.status != "active":
        raise PermissionDenied(gettext("Only an active membership can hold a card."))
    # A revoked card stays as a redacted record and never blocks issuing a new one.
    if MemberCard.objects.filter(membership=membership, revoked_at__isnull=True).exists():
        raise PermissionDenied(gettext("This membership already holds a card; reissue it instead."))
    card = _issue_locked(actor, membership, printed_name)
    from apps.card_designs.notifications import card_issued
    transaction.on_commit(lambda: card_issued("member_card", card.pk), robust=True)  # same notice as auto-issue (623)
    return card


def _issue_locked(actor, membership, printed_name, *, automatic=False):
    card = MemberCard.objects.create(
        makerspace_id=membership.makerspace_id,
        membership=membership,
        card_number=_next_card_number(membership.makerspace_id),
        number_text=_number_text(membership),
        verify_show_name=_show_name_default(membership.makerspace_id),
        printed_name=printed_name or "",
    )
    QrCode.objects.create(
        makerspace_id=card.makerspace_id,
        target_type=QrCode.TargetType.MEMBER_CARD,
        target_id=card.pk,
        created_by=actor,
    )
    from apps.card_designs.lifecycle import on_issue
    on_issue("member_card", card)
    from apps.makerspaces.membership_join_fields import apply_join_photo
    transaction.on_commit(lambda: apply_join_photo(card), robust=True)  # parity O-B2: a photo from the join form
    audit.record(actor, "member_card.created", makerspace=membership.makerspace, target=card, meta={"card_id": card.pk, "card_number": card.card_number})
    if automatic:
        audit.record(actor, "member_card.auto_issued", makerspace=membership.makerspace, target=card, meta={"card_id": card.pk, "card_number": card.card_number})
    else:
        audit.record(actor, "member_card.issued", makerspace=membership.makerspace, target=card, meta={"card_id": card.pk, "card_number": card.card_number})
    return card


@transaction.atomic
def auto_issue(membership_id):
    """Release 2 L3: issue on activation when the space turned auto-issue on (idempotent).

    Renewals and re-activations keep an existing live card and its QR. Runs after the
    activation commits, as the system; a failure here never undoes the activation.
    """
    from apps.makerspaces.models import MemberCardSettings
    from apps.makerspaces.platform import module_enabled
    membership = lock_related_makerspaces(
        MakerspaceMembership.objects.select_related('makerspace', 'user')
        .filter(pk=membership_id), role="write",
    ).select_for_update(of=('self', 'user')).first()
    if (membership is None or membership.status != "active" or not module_enabled(membership.makerspace, "membership")
            or not MemberCardSettings.objects.filter(makerspace_id=membership.makerspace_id, auto_issue=True).exists()
            or MemberCard.objects.filter(membership=membership, revoked_at__isnull=True).exists()):
        return None
    from apps.card_designs.numbering import CardNumberExhausted
    from apps.managed_hosting.extra_quotas import ExtraQuotaReached, check_extra_quota
    try:
        # A card limit or an exhausted numbering scheme must never undo or block the activation.
        check_extra_quota(membership.makerspace, "member_cards_issued_monthly")
        card = _issue_locked(None, membership, "", automatic=True)
    except (ExtraQuotaReached, CardNumberExhausted) as exc:
        audit.record(None, "member_card.auto_issue_skipped", makerspace=membership.makerspace, target=membership,
                     meta={"membership_id": membership.pk, "reason": getattr(exc, "default_code", None) or "quota"})
        return None
    from apps.card_designs.notifications import card_issued
    transaction.on_commit(lambda: card_issued("member_card", card.pk), robust=True)
    return card


@transaction.atomic
def reissue_card(actor, card, *, reason):
    """Rotate the QR: the old payload keeps resolving as REVOKED and stays in scan history."""
    if card.membership is not None:  # a purged account leaves a revoked card with no membership
        require_member_account(card.membership.user)  # every community boundary refuses a non-member first
    _require(actor, rbac.Action.MANAGE_MEMBER_CARDS, card.makerspace_id)
    if reason not in REISSUE_REASONS:
        raise PermissionDenied(gettext("Unknown reissue reason."))
    return reissue_locked(actor, card, reason=reason)


def reissue_locked(actor, card, *, reason):
    """Rotate the QR and verify token of a live card, keeping its number. `reason` is audit meta only."""
    lock_makerspaces((card.makerspace_id,), role="write", serialize=True)  # the strength revoke_qr_code needs
    card = MemberCard.objects.select_for_update().get(pk=card.pk)
    if not card.is_active:
        raise PermissionDenied(gettext("A revoked card cannot be reissued; issue a new one."))
    require_member_account(card.membership.user)
    old = active_qr(card)
    if old is not None:
        revoke_qr_code(actor, old)
    QrCode.objects.create(
        makerspace_id=card.makerspace_id,
        target_type=QrCode.TargetType.MEMBER_CARD,
        target_id=card.pk,
        created_by=actor,
    )
    card.template_version_at_issue += 1
    card.issued_at = timezone.now()
    card.save(update_fields=["template_version_at_issue", "issued_at", "updated_at"])
    from apps.card_designs.lifecycle import on_reissue
    on_reissue("member_card", card)
    audit.record(actor, "member_card.reissued", makerspace=card.makerspace, target=card, meta={"card_id": card.pk, "card_number": card.card_number, "reason": reason})
    return card


# A revoked card is never reprinted: the review/reprint columns go too (no flag, no stale note).
_REDACTED = {
    "printed_name": "", "photo_object_key": "", "photo_content_type": "", "photo_size_bytes": None,
    "photo_consent_at": None, "photo_consent_version": "", "photo_consent_locale": "",
    "photo_review_state": "none", "photo_review_note": "", "photo_reviewed_at": None,
    "photo_reprint_needed": False, "photo_reprint_marked_at": None,
}


def redact(card):
    """Delete the face photo and blank the name; used on revoke and purge. An already blank card is not written again."""
    stale = any(getattr(card, name) != blank for name, blank in _REDACTED.items())
    if card.photo_object_key:
        member_card_storage.delete_photo(card)
    if stale:
        for name, blank in _REDACTED.items():
            setattr(card, name, blank)
        card.save(update_fields=[*_REDACTED, "updated_at"])


@transaction.atomic
def revoke_card(actor, card, *, reason="revoked", note=""):
    _require(actor, rbac.Action.MANAGE_MEMBER_CARDS, card.makerspace_id)
    return _revoke(actor, card, reason=reason, note=note)


def revoke_for_membership(actor, membership):
    """Revoke every live card of a membership that has just been revoked.

    Called from `revoke_membership`, which is core RBAC and runs whether or not the
    `membership` module is installed, so this carries no module gate and no card action:
    the authority to revoke the MEMBERSHIP is the authority here. A revoked member's card
    must not stay a live credential with their name and face on it.
    """
    for card in MemberCard.objects.filter(membership=membership, revoked_at__isnull=True):
        _revoke(actor, card, reason="membership_revoked")


def _revoke(actor, card, *, reason, note=""):
    lock_makerspace(card.makerspace_id, role="write", no_key=True)
    card = MemberCard.objects.select_for_update().get(pk=card.pk)
    if card.revoked_at is not None:
        return card
    qr = active_qr(card)
    if qr is not None:
        revoke_qr_code(actor, qr)
    card.revoked_at = timezone.now()
    card.revoked_reason = reason = reason if reason in MEMBER_REVOKE_REASONS else "other"
    # The free-text reason is scoped PII on the row, never audit meta.
    card.revoked_note = (note or "")[:500]
    card.save(update_fields=["revoked_at", "revoked_reason", "revoked_note", "updated_at"])
    redact(card)
    from apps.card_designs.lifecycle import on_revoke
    on_revoke("member_card", card)
    audit.record(actor, "member_card.revoked", makerspace=card.makerspace, target=card, meta={"card_id": card.pk, "card_number": card.card_number, "reason": reason})
    return card


@transaction.atomic
def record_print(actor, cards, *, desk_print_operation=None):
    now = timezone.now()
    ordered = sorted(cards, key=lambda card: card.pk)
    lock_makerspaces((card.makerspace_id for card in ordered), role="write")
    for requested_card in ordered:
        card = MemberCard.objects.select_for_update().get(
            pk=requested_card.pk, makerspace_id=requested_card.makerspace_id,
        )
        card.print_count += 1
        card.last_printed_at = now
        # JOIN-D: printing the current face clears "reprint needed" (not while the photo is withheld).
        card.save(update_fields=["print_count", "last_printed_at", *member_card_storage.photo_review.cleared_by_print(card), "updated_at"])
        meta = {"card_id": card.pk, "card_number": card.card_number, "count": card.print_count}
        if desk_print_operation:
            meta["desk_print_operation"] = desk_print_operation
        audit.record(actor, "member_card.printed", makerspace=card.makerspace, target=card, meta=meta)


@transaction.atomic
def resolve(actor, makerspace, payload):
    """Audit identified scans, including scans of inactive and revoked cards."""
    _require(actor, rbac.Action.SCAN_MEMBER_CARDS, makerspace.pk)
    lock_makerspaces((makerspace.pk,), role="write")
    from apps.card_designs.scan import desk_payload_for
    payload = desk_payload_for(makerspace, payload)
    qr = QrCode.objects.filter(
        payload=payload, makerspace=makerspace, target_type=QrCode.TargetType.MEMBER_CARD
    ).first()
    if qr is None:
        raise Http404
    card = MemberCard.objects.select_related("membership__user").filter(pk=qr.target_id, makerspace=makerspace).first()
    require_user_in_scope(actor, makerspace.pk, getattr(card.membership if card else None, "user_id", None),
                          rbac.Action.SCAN_MEMBER_CARDS)
    QrScanEvent.objects.create(makerspace=makerspace, qr_code=qr, actor=actor, context=QrScanEvent.Context.MEMBER_LOOKUP)
    outcome = "ok"
    if qr.status != QrCode.Status.ACTIVE:
        outcome = "revoked"
    elif card is None or not card.is_active or card.membership.status != "active":
        outcome = "inactive"
    audit.record(actor, "member_card.scanned", makerspace=makerspace, target=card or qr, meta={"outcome": outcome, "qr_id": qr.pk})
    if outcome != "ok":
        return {"outcome": outcome}
    return {
        "outcome": "ok",
        "card_id": card.pk,
        "card_number": card.card_number,
        "printed_name": card.printed_name,
        "membership_id": card.membership_id,
        "membership_status": card.membership.status,
        "photo_url": member_card_storage.photo_url(card) if pii_visible(actor, makerspace.pk) else None,
    }
