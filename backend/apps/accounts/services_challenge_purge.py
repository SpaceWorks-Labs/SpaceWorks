"""Retention for spent auth challenges.

Every sign-in or verification attempt writes a row holding an email address or a phone
number, and nothing deleted them. Volume is modest but unbounded, and the rows are
personal data with no expiry -- the kind of table that is fine for a year and then is not.

Only SPENT rows go: consumed, expired, or attempt-exhausted. A live challenge is never
touched regardless of age, so this can never invalidate a code somebody is mid-way
through using. The window is generous on purpose: "I never got my code" is a real support
question, and answering it needs the row to still exist for a while.
"""
from apps.operations.cloud_jobs import bounded


import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from apps.accounts.constants import VERIFICATION_CHALLENGE_MAX_ATTEMPTS

logger = logging.getLogger(__name__)

RETENTION = timedelta(days=30)


def _spent(now):
    """Rows that can no longer be redeemed, whatever their age."""
    return (
        Q(consumed_at__isnull=False)
        | Q(expires_at__lt=now)
        | Q(failed_attempts__gte=VERIFICATION_CHALLENGE_MAX_ATTEMPTS)
    )


def purge_spent_challenges(*, retention=RETENTION):
    """Delete spent auth challenges and aged password-reset envelopes.

    Returns a per-model count. Each model is deleted independently so one failure cannot
    prevent the other from being cleaned -- this runs unattended, and a periodic task that
    aborts halfway leaves the operator with no signal beyond a log line.
    """
    from apps.accounts.models import EmailVerificationChallenge
    from apps.accounts.models_phone import PhoneVerificationChallenge
    from apps.accounts.models_password_reset import PasswordResetEnvelope
    from apps.accounts.models_mfa import MFAChallenge
    from django.conf import settings

    now = timezone.now()
    cutoff = now - retention
    deleted = {}
    # Provider recovery stores an encrypted PKCE verifier and an optional app
    # anchor. Expired proofs have no authority and follow auth-state retention.
    from apps.accounts.models_account_restore import AccountRestoreIntent
    label = AccountRestoreIntent._meta.label
    try:
        from django.db import transaction
        from apps.audit.services import record
        with transaction.atomic():
            count, _ = bounded.delete(AccountRestoreIntent.objects.filter(expires_at__lt=cutoff), label)
            if count:
                record(None, "auth.account_restore_intents_purged", meta={"count": count})
        deleted[label] = count
    except Exception:
        logger.exception("auth_challenge_purge_failed", extra={"model": label})
        deleted[label] = 0
    for model in (EmailVerificationChallenge, PhoneVerificationChallenge, MFAChallenge):
        label = model._meta.label
        spent = _spent(now) if model is not MFAChallenge else (
            Q(consumed_at__isnull=False) | Q(expires_at__lt=now)
            | Q(attempts__gte=settings.MFA_MAX_ATTEMPTS)
        )
        try:
            count, _ = (
                bounded.delete(model.objects.filter(spent).filter(created_at__lt=cutoff), label)
            )
            deleted[label] = count
        except Exception:
            logger.exception("auth_challenge_purge_failed", extra={"model": label})
            deleted[label] = 0

    # PasswordResetEnvelope is an upserted queue row, not an append-only challenge.
    # `requested_at` is therefore its non-terminal age source; `expires_at` may never
    # exist for an attacker-submitted address stranded before issuance.
    label = PasswordResetEnvelope._meta.label
    try:
        count, _ = bounded.delete(PasswordResetEnvelope.objects.filter(
            Q(terminal_at__isnull=False, terminal_at__lt=cutoff)
            | Q(terminal_at__isnull=True, requested_at__lt=cutoff)
        ), label)
        deleted[label] = count
    except Exception:
        logger.exception("auth_challenge_purge_failed", extra={"model": label})
        deleted[label] = 0
    # Account-merge intents (U-C): an abandoned or finished intent is spent proof state.
    # The durable outcome is the AccountMergeRecord, which never points at an intent.
    from apps.accounts.models_account_merge import AccountMergeIntent
    label = AccountMergeIntent._meta.label
    try:
        count, _ = bounded.delete(AccountMergeIntent.objects.filter(expires_at__lt=cutoff), label)
        deleted[label] = count
    except Exception:
        logger.exception("auth_challenge_purge_failed", extra={"model": label})
        deleted[label] = 0
    from apps.accounts.models_reauthentication import ReauthenticationSession
    # Step-up proof is platform session state, never tenant-owned retention.
    label = ReauthenticationSession._meta.label
    try:
        from django.db import transaction
        from apps.audit.services import record
        with transaction.atomic():
            count, _ = bounded.delete(ReauthenticationSession.objects.filter(updated_at__lt=cutoff), label)
            if count:
                record(None, "auth.reauthentication_proofs_purged", meta={"count": count})
        deleted[label] = count
    except Exception:
        logger.exception("auth_challenge_purge_failed", extra={"model": label})
        deleted[label] = 0
    # Decision 949: a spent Supabase/Firebase token record protects nothing once the token itself
    # has expired (it is refused on `exp`), so it goes then, not after the 30-day window.
    from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
    label = HostedIdpConsumedToken._meta.label
    try:
        count, _ = bounded.delete(HostedIdpConsumedToken.objects.filter(expires_at__lt=now), label)
        deleted[label] = count
    except Exception:
        logger.exception("auth_challenge_purge_failed", extra={"model": label})
        deleted[label] = 0
    from apps.accounts.anonymous_auth_retention import purge_anonymous_auth_rows
    deleted.update(purge_anonymous_auth_rows(now, cutoff))
    # S-B: remembered devices, familiar networks, alert links and passkey ceremonies.
    from apps.accounts.login_risk_retention import purge_login_risk_state
    deleted.update(purge_login_risk_state(now))
    # Profile photo uploads that were never finalised have no row; they are found in the bucket.
    from apps.accounts.profile_photo_sweep import sweep_staged_profile_uploads
    sweep_staged_profile_uploads(now)
    logger.info("auth_challenge_purge_complete", extra={"deleted": deleted})
    return deleted
