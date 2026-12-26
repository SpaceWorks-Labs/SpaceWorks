"""One-time email codes for account-less borrow requests (owner decision #80).

A space without member accounts lets a public borrower ask with name, phone and email.
The email must be proven before the request exists, so nobody can file a request against
someone else's address. This reuses the member sign-up OTP machinery rather than a second
implementation: the `EmailVerificationChallenge` table, its code generator and HMAC
digest, its 10-minute expiry, 60-second resend cooldown and 5-attempt cap, the platform
OTP quota and the same verification mail.

Two differences, both deliberate: a challenge is owned by the makerspace's inert
`anonymous_requester` principal (there is no borrower account), and its `email` column
holds a per-makerspace fingerprint of the address, never the address itself -- the only
plaintext copy is the request's encrypted contact snapshot.
"""

import hmac
import logging

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import Throttled, ValidationError

from apps.accounts.audit_events import fingerprint
from apps.accounts.models import EmailVerificationChallenge
from apps.accounts.services_registration import (
    _digest,
    _generate_otp,
)
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.hardware_requests.constants import CONTACT_CODES_PER_ADDRESS_PER_HOUR
from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
from apps.accounts.constants import INVALID_VERIFICATION_CODE, VERIFICATION_CHALLENGE_MAX_ATTEMPTS
from apps.accounts.constants import EMAIL_VERIFICATION_RESEND_COOLDOWN, EMAIL_VERIFICATION_TTL

logger = logging.getLogger(__name__)
_ADDRESS_WINDOW_SECONDS = 3600


def normalize_email(email):
    return str(email or "").strip().lower()


def email_key(makerspace, email):
    return fingerprint(f"borrower-email:{makerspace.pk}:{normalize_email(email)}")


def _usable(principal, key, now):
    return EmailVerificationChallenge.objects.filter(
        user=principal, email=key, consumed_at__isnull=True,
        failed_attempts__lt=VERIFICATION_CHALLENGE_MAX_ATTEMPTS, expires_at__gt=now,
    )


def _address_key(email):
    return f"contact-code:address:{fingerprint(email)}"


def _address_spent(email):
    """This address already got its hourly share of codes, from any space or route (aud-security F4)."""
    try:
        return int(cache.get(_address_key(email)) or 0) >= CONTACT_CODES_PER_ADDRESS_PER_HOUR
    except Exception:  # cache outage: the cooldown and the daily quota still hold
        logger.warning("contact_code_cache_unavailable", exc_info=True)
        return False


def _count_address(email):
    try:
        if not cache.add(_address_key(email), 1, _ADDRESS_WINDOW_SECONDS):
            cache.incr(_address_key(email))
    except Exception:
        logger.warning("contact_code_cache_unavailable", exc_info=True)


def issue_code(makerspace, email):
    """Create a fresh code for this address and mail it. Never reveals delivery state."""
    from apps.integrations.email import send_email_verification_otp
    from apps.makerspaces.limits import reserve_platform_otp_quota

    email = normalize_email(email)
    if _address_spent(email):
        raise Throttled(wait=_ADDRESS_WINDOW_SECONDS)
    principal = get_or_create_anonymous_requester(makerspace)
    key = email_key(makerspace, email)
    with transaction.atomic():
        # Serialise concurrent senders on the requester principal's row so the cooldown check below and the insert
        # are one step (two simultaneous requests would otherwise both pass it and both mail a live code).
        type(principal).objects.select_for_update().filter(pk=principal.pk).first()
        now = timezone.now()
        if EmailVerificationChallenge.objects.filter(
            user=principal, email=key, last_sent_at__gte=now - EMAIL_VERIFICATION_RESEND_COOLDOWN,
        ).exists():
            raise Throttled(wait=EMAIL_VERIFICATION_RESEND_COOLDOWN.total_seconds())
        _usable(principal, key, now).update(consumed_at=now)
        code = _generate_otp()
        EmailVerificationChallenge.objects.create(
            user=principal, email=key, code_digest=_digest(code),
            expires_at=now + EMAIL_VERIFICATION_TTL, last_sent_at=now,
        )
        quota_reserved = reserve_platform_otp_quota(account_mail=False)
    _count_address(email)
    sent = False
    if quota_reserved:
        try:
            sent = bool(send_email_verification_otp(email, code))
        except Exception:
            logger.exception("borrower_email_code_dispatch_failed")
    with transaction.atomic():
        lock_makerspaces((makerspace.pk,), role="write")
        audit.record(None, "request.contact_code_sent", makerspace=makerspace,
                     meta={"email_hash": key, "email_sent": sent})


def check_code(makerspace, email, code):
    """Confirm the code WITHOUT spending it -- the kit preview before a checkout (#104).

    The checkout that follows consumes the same code; a wrong guess here still burns an
    attempt and is audited, so previews cannot be used to brute-force a code.
    """
    return consume_code(makerspace, email, code, spend=False)


def spent_code_matches(makerspace, email, code, *, spent_at):
    """Whether this is the still-unexpired code that was spent at exactly ``spent_at``.

    Lets a retried checkout prove the address again after its own first call used the code.
    """
    challenge = EmailVerificationChallenge.objects.filter(
        user=get_or_create_anonymous_requester(makerspace), email=email_key(makerspace, email),
        consumed_at=spent_at, expires_at__gt=timezone.now(),
    ).first()
    return challenge is not None and hmac.compare_digest(challenge.code_digest, _digest(str(code or "").strip()))


def spend_code(challenge_pk):
    """Use up a checked code inside the transaction that writes the loan or request (decision 2220).

    One conditional update, so two uses of one code cannot both pass; the loser's work rolls back.
    """
    now = timezone.now()
    spent = EmailVerificationChallenge.objects.filter(
        pk=challenge_pk, consumed_at__isnull=True, expires_at__gt=now,
        failed_attempts__lt=VERIFICATION_CHALLENGE_MAX_ATTEMPTS,
    ).update(consumed_at=now)
    if spent != 1:
        raise ValidationError({"email_code": INVALID_VERIFICATION_CODE})


def consume_code(makerspace, email, code, *, spend=True):
    """Consume the newest usable code for this address, or refuse with one generic error.

    A wrong code burns an attempt and is audited in its own committed transaction, so a
    later rollback of the caller cannot reopen the guess.
    """
    principal = get_or_create_anonymous_requester(makerspace)
    key = email_key(makerspace, email)
    with transaction.atomic():
        lock_makerspaces((makerspace.pk,), role="write")
        challenge = _usable(principal, key, timezone.now()).select_for_update().order_by("-created_at").first()
        now = timezone.now()
        if challenge is not None and challenge.expires_at <= now:
            challenge = None
        matched = challenge is not None and hmac.compare_digest(
            challenge.code_digest, _digest(str(code or "").strip()),
        )
        if matched and spend:
            challenge.consumed_at = now
            challenge.save(update_fields=["consumed_at"])
        elif not matched:
            if challenge is not None:
                challenge.failed_attempts += 1
                challenge.save(update_fields=["failed_attempts"])
            audit.record(None, "request.contact_code_failed", makerspace=makerspace,
                         meta={"email_hash": key})
    if not matched:
        raise ValidationError({"email_code": INVALID_VERIFICATION_CODE})
    return challenge
