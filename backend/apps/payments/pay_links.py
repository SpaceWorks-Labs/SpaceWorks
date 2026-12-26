"""Secure pay links for account-less charges staff raised (lane L5, X19).

Rules: the charge is pending, belongs to no account (no member, or a walk-in, who cannot
sign in), and was raised by a member of staff of the space; the link is signed by possession of a 256-bit random token (only its
SHA-256 is stored), expires (14 days by default, 60 at most), names exactly one charge,
and shows nothing about who owes it. Registration is NOT payable this way: event
registration still requires an account (Hard Rule), so its charges always have one.
"""

from django.utils.translation import gettext
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.platform import feature_enabled
from apps.payments.models import Payment, PaymentPayLink
from apps.payments.reconciliation import PaymentConflict
from apps.payments.unit_payer_scope import require_payer_in_scope

DEFAULT_DAYS = 14
MAX_DAYS = 60


class PayLinkRefused(PaymentConflict):
    def __init__(self, detail, code):
        self.detail = {"detail": detail, "code": code}


def digest(token):
    return hashlib.sha256(str(token or "").encode()).hexdigest()


def link_url(token):
    base = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
    return f"{base}/pay/{token}"


def checkout_attempt(payment_id):
    """persona-fx-public r3 F1: an opaque, non-secret id of ONE account-less checkout's charge.

    It rides in the provider's return address, and the pay-link read returns the same value, so the
    return page shows a receipt only for the charge that was just paid, never an earlier one left in
    the tab. It reveals nothing (an HMAC under SECRET_KEY) and cannot be derived from the charge number.
    """
    from django.utils.crypto import salted_hmac

    return salted_hmac("payments.pay-complete-attempt", str(payment_id)).hexdigest()[:24]


def completion_url(payment_id=None):
    base = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
    if payment_id is None:
        return f"{base}/pay/complete"
    return f"{base}/pay/complete?attempt={checkout_attempt(payment_id)}"


def checkout_return_url(url, outcome):
    """The provider's success/cancel address: `outcome` joined to `url`, which may already carry a query."""
    return f"{url}{'&' if '?' in url else '?'}checkout={outcome}"


def payer_has_no_account(member_id, walk_in_ids):
    """persona-fx-borrowers F6: a walk-in is a person record with no way to sign in, so their charge takes a pay link too."""
    return member_id is None or member_id in walk_in_ids


def walk_in_ids(member_ids):
    from apps.accounts.models import User
    member_ids = {pk for pk in member_ids if pk is not None}
    return set(User.objects.filter(pk__in=member_ids, is_walk_in=True).values_list("pk", flat=True)) if member_ids else set()


def paid_by_link(payment):
    """The one rule for who may use a pay link, read again at every step: creating, opening, claiming and paying.

    It reads the walk-in marker fresh, so a link ends the moment the walk-in's record becomes an account.
    """
    return payer_has_no_account(payment.member_id, walk_in_ids([payment.member_id]))


def payer_return_url(payment, member_area_url):
    """Where a hosted checkout sends the payer back to. ``member_area_url`` answers for a space.

    Return the payer to the space they reached the charge THROUGH, not the one that owns it. For a
    collaborative-event charge those differ: host A owns the payment, member space B routed it, and B is the only
    member area the visitor can actually sign into -- `via_makerspace` is exactly that routing record. Sending them
    to A lands them in a space where they hold no membership. Archived spaces then resolve to the central recovery
    route instead of a dead tenant domain. A payer with no account has no member area to return to.
    """
    if paid_by_link(payment):
        return completion_url(payment.pk)
    return member_area_url(payment.via_makerspace or payment.makerspace)


def _raised_by_staff(payment):
    """The charge's creator holds staff authority here (any action beyond the Member role)."""
    from apps.makerspaces.roles import MEMBER_ROLE_DEFINITION

    creator = payment.created_by
    if creator is None:
        return False
    return bool(rbac.effective_actions(creator, payment.makerspace_id) - set(MEMBER_ROLE_DEFINITION[2]))


@transaction.atomic
def create_link(*, actor, makerspace_id, payment_id, days=DEFAULT_DAYS, email=""):
    from apps.payments.reconciliation import _require_record_authority

    lock_makerspaces((makerspace_id,), role="write")
    payment = Payment.objects.select_for_update(of=("self",)).select_related("makerspace", "created_by").filter(
        pk=payment_id, makerspace_id=makerspace_id).first()
    if payment is None:
        from rest_framework.exceptions import NotFound
        raise NotFound(gettext("Payment not found."))
    require_payer_in_scope(actor, payment)
    _require_record_authority(actor, [payment])
    if payment.status != Payment.Status.PENDING:
        raise PayLinkRefused(gettext("Only a pending charge can be paid by link."), "payment_terminal")
    if not paid_by_link(payment):
        raise PayLinkRefused(gettext("This charge belongs to an account; the payer signs in to pay it."), "pay_link_has_account")
    if not _raised_by_staff(payment):
        raise PayLinkRefused(gettext("Pay links are only for charges staff raised."), "pay_link_not_staff_raised")
    now = timezone.now()
    PaymentPayLink.objects.filter(payment=payment, revoked_at__isnull=True).update(revoked_at=now)
    token = secrets.token_urlsafe(32)
    link = PaymentPayLink.objects.create(
        makerspace=payment.makerspace, payment=payment, token_digest=digest(token), created_by=actor,
        expires_at=now + timedelta(days=max(1, min(int(days), MAX_DAYS))))
    audit.record(actor, "payment.pay_link_created", makerspace=payment.makerspace, target=payment,
                 meta={"pay_link_id": link.pk, "emailed": bool(email)})
    if email:
        _send(payment, token, email, link)
    return link, token


def _send(payment, token, email, link):
    from apps.makerspaces.local_time import clock_text
    from apps.operations.notifications_p2 import direct_mail_unless_routed

    space = payment.makerspace
    text = (f"{space.name} has asked you to pay {payment.currency.upper()} {payment.amount} "
            f"for {payment.subject_label or payment.get_subject_type_display()}.\n"
            f"Pay securely here: {link_url(token)}\nThis link expires on {clock_text(space.timezone, link.expires_at)}.")
    direct_mail_unless_routed(space=space, source_kind="payments.pay_link", row=link, revision=str(link.pk),
                              event="pay_link_sent", owner=None, to_email=email,
                              subject=gettext('Payment request from {name}').format(name=space.name), text=text, stream="payments",
                              audience="requester", feature="", persist_body=False, address_owner=False)


def resolve(token, *, payment=None):
    """Resolve a live token for an account-less charge, including settled charges."""
    if not token or len(token) > 128:
        return None
    links = PaymentPayLink.objects.select_related("payment__makerspace").filter(
        token_digest=digest(token), revoked_at__isnull=True, expires_at__gt=timezone.now(),
    )
    if payment is not None:
        links = links.filter(payment=payment, payment__makerspace_id=payment.makerspace_id)
    link = links.first()
    return link if link is not None and paid_by_link(link.payment) else None


def require_live_link(token, *, payment=None):
    link = resolve(token, payment=payment)
    if link is None or not feature_enabled(link.payment.makerspace, "billing.pay_links"):
        raise NotFound({"detail": gettext("This payment link is not valid."), "code": "pay_link_invalid"})
    return link


@transaction.atomic
def mark_used(link):
    lock_makerspaces((link.payment.makerspace_id,), role="write")
    link = PaymentPayLink.objects.select_for_update(of=("self",)).filter(
        pk=link.pk, payment__makerspace_id=link.payment.makerspace_id,
        revoked_at__isnull=True, expires_at__gt=timezone.now(),
    ).first()
    if link is None:
        raise NotFound({"detail": gettext("This payment link is not valid."), "code": "pay_link_invalid"})
    first = link.last_used_at is None
    PaymentPayLink.objects.filter(pk=link.pk).update(last_used_at=timezone.now())
    if first:
        audit.record(None, "payment.pay_link_used", makerspace=link.payment.makerspace, target=link.payment,
                     meta={"pay_link_id": link.pk})
