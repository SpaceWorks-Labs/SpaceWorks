"""Opaque, expiring first-factor proofs; no JWT exists until the second factor succeeds.

A challenge's ``purpose`` is ``login`` (a second factor, or enrolment) or ``risk`` (S-B's
unusual-sign-in check: an emailed code, ``mfa_source=email_code``, never VERIFIED). Any
other purpose -- a re-authentication intent -- never completes a sign-in here.
"""

from django.utils.translation import gettext
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import audit_events, mfa_hold
from apps.accounts.login_security_contract import (
    FACTOR_EMAIL_CODE, FACTOR_PASSKEY, LOGIN_CODE_INVALID, PASSKEY_FAILED, PURPOSE_LOGIN, PURPOSE_RISK,
)
from apps.accounts.mfa_crypto import new_secret, provisioning_uri
from apps.accounts.mfa_policy import EMAIL_CODE, assert_available, is_enrolled, stamp
from apps.accounts.models import User
from apps.accounts.models_mfa import MFAChallenge, UserMFA
from apps.accounts.password_reset_crypto import credential_fingerprint
from apps.accounts.services_mfa import active, enable
from apps.accounts.tokens import current_auth_generation
from apps.accounts.services_device_grants import DeviceSuperadminNotSupported, audit_grant_refusal
from apps.accounts.session_issuance import lock_session_user
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.secrets import decrypt_value, encrypt_value


SETTINGS_ENROLL = "settings_enroll"
LOGIN_PURPOSES = (None, PURPOSE_LOGIN, PURPOSE_RISK)


def digest(raw):
    return hashlib.sha256(str(raw).encode()).hexdigest()


@transaction.atomic
def start(user, *, context, purpose=PURPOSE_LOGIN):
    risk = purpose == PURPOSE_RISK
    if not risk:  # the unusual-sign-in code is not "two-step sign-in" and works with it off
        assert_available(user)  # S-A: staff MFA is never paused by the platform switch
    user = lock_session_user(user)
    active(user)
    if risk:
        from apps.accounts.login_code_flow import assert_mail_budget
        assert_mail_budget(user)
    from apps.accounts.surface_policy import assert_surface, token_kind
    assert_surface(user, context.get("surface"), request=None)
    context = {**context, "purpose": purpose, "kind": token_kind(user),
               "credential_generation": user.credential_generation}
    row, _ = UserMFA.objects.get_or_create(user=user)
    raw = secrets.token_urlsafe(32)
    ttl = settings.LOGIN_CODE_TTL_SECONDS if risk else settings.MFA_CHALLENGE_TTL_SECONDS
    challenge = MFAChallenge.objects.create(
        user=user, token_digest=digest(raw), mfa_version=row.version,
        credential_fingerprint=credential_fingerprint(user, user.email),
        auth_generation=current_auth_generation(), context=context,
        expires_at=timezone.now() + timedelta(seconds=ttl),
    )
    audit_events.record_auth_event(user, "auth.mfa_challenge_created", target=user)
    if risk:
        from apps.accounts.login_code_flow import issue
        issue(challenge)
    from apps.accounts.mfa_challenge_factors import offered
    return {"mfa_required": True, "enrollment_required": not risk and not is_enrolled(user, row),
            "challenge": raw, "expires_in": ttl, "purpose": purpose, "factors": offered(user, row, context)}


def _settings_device(challenge):
    device = challenge.context.get("device") or {}
    return device if device.get("purpose") == SETTINGS_ENROLL else None


def _same_settings_device(challenge, request):
    """A settings enrollment started on a device never finishes on another session.

    Starting enrollment invalidates the caller's tokens (the new MFA row changes the
    version they were minted against), so, as on the web, the challenge itself is the
    credential for enroll/confirm. A presented session must still be that same grant;
    issue_session refuses browser headers and re-issues only on the recorded grant.
    """
    device = _settings_device(challenge)
    if device is None:
        return True
    grant = getattr(request, "device_grant", None)
    if grant is not None and str(grant.pk) != device["grant_id"]:
        return False
    return getattr(request, "auth", None) is None or grant is not None


def _kept_grant(challenge, user):
    from apps.accounts.models_devices import DeviceGrant
    device = _settings_device(challenge)
    if device is None:
        return None
    grant = DeviceGrant.objects.filter(pk=device["grant_id"], user=user,
                                       status=DeviceGrant.Status.ACTIVE).first()
    if grant is None:
        raise AuthenticationFailed(gettext("Device authorization is no longer active."))
    return grant


def _locked(raw, request, *, issuing=False):
    candidate = MFAChallenge.objects.filter(token_digest=digest(raw)).values("pk", "user_id", "context").first()
    if candidate is None:
        raise AuthenticationFailed(gettext("Invalid or expired MFA challenge."))
    device = candidate["context"].get("device") or {}
    if issuing and device and not device.get("grant_id"):
        tenant_id = device.get("staff_makerspace_id")
        if tenant_id is None and device.get("event_id") is not None:
            from apps.accounts.services_event_grants import event_makerspace
            space = event_makerspace(device["event_id"])
            tenant_id = space.pk if space else None
        lock_makerspaces((tenant_id,), role="write")
    # Use the same User -> credential -> challenge lock order as management/recovery.
    user = User.objects.select_for_update().get(pk=candidate["user_id"])
    row = UserMFA.objects.select_for_update().get(user=user)
    challenge = MFAChallenge.objects.select_for_update().filter(pk=candidate["pk"], context=candidate["context"]).first()
    if challenge is None or challenge.context.get("purpose") not in LOGIN_PURPOSES:
        # A re-authentication intent's challenge never completes a sign-in.
        raise AuthenticationFailed(gettext("Invalid or expired MFA challenge."))
    active(user)
    from apps.accounts.surface_policy import assert_surface, validate_account_token
    validate_account_token(user, challenge.context)
    assert_surface(user, challenge.context.get("surface"), request=request)
    from apps.accounts.social_nonces import request_origin
    origin = request_origin(request)
    if challenge.context.get("surface") == "control":
        if request.path != "/mfa/control/" or request.user.pk != user.pk:
            raise AuthenticationFailed(gettext("Invalid or expired MFA challenge."))
        from urllib.parse import urlsplit
        origin = urlsplit(request.build_absolute_uri("/")).geturl().rstrip("/")
    valid = (challenge.consumed_at is None and challenge.expires_at > timezone.now()
             and challenge.attempts < settings.MFA_MAX_ATTEMPTS
             and challenge.auth_generation == current_auth_generation()
             and challenge.context.get("credential_generation") == user.credential_generation
             and challenge.credential_fingerprint == credential_fingerprint(user, user.email)
             and challenge.mfa_version == row.version
             and challenge.context.get("origin", "") == origin
             and _same_settings_device(challenge, request))
    if not valid:
        raise AuthenticationFailed(gettext("Invalid or expired MFA challenge."))
    return challenge, user, row


@transaction.atomic
def enroll(raw, request):
    challenge, user, row = _locked(raw, request)
    assert_available(user)
    if challenge.context.get("purpose") == PURPOSE_RISK:
        raise AuthenticationFailed(gettext("Invalid or expired MFA challenge."))
    if row.enabled_at:
        raise AuthenticationFailed(gettext("MFA is already enrolled."))
    if not challenge.pending_secret:
        challenge.pending_secret = encrypt_value(new_secret())
        challenge.save(update_fields=["pending_secret"])
        audit_events.record_auth_event(user, "auth.mfa_enrollment_started", target=user)
    secret = decrypt_value(challenge.pending_secret)
    uri = provisioning_uri(secret, user.username)
    import base64
    import io
    import segno
    output = io.BytesIO()
    segno.make(uri, micro=False).save(output, kind="png", scale=5)
    return {"secret": secret, "provisioning_uri": uri,
            "qr_data_url": "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()}


def finish(raw, code, request, *, enrolling=False, factor=None, webauthn=None):
    try:
        return _finish(raw, code, request, enrolling=enrolling, factor=factor, webauthn=webauthn)
    except DeviceSuperadminNotSupported as exc:
        # _finish's transaction has rolled back, including any enrollment changes.
        audit_grant_refusal(exc)
        raise


def _verify(challenge, user, row, request, *, code, enrolling, factor, webauthn):
    """``(valid, method, recovery_codes)``; ``method`` is the proof to stamp."""
    if challenge.context.get("purpose") == PURPOSE_RISK:
        from apps.accounts.login_code_flow import verify
        valid = not enrolling and factor in (None, FACTOR_EMAIL_CODE) and verify(challenge, code)
        return valid, EMAIL_CODE, None
    if enrolling and not row.enabled_at and challenge.pending_secret:
        # Settings enrollment on a device keeps that grant and re-issues its tokens.
        keep = _kept_grant(challenge, user)
        codes = enable(user, row, decrypt_value(challenge.pending_secret), code, keep_grant=keep)
        return codes is not None, "totp", codes
    if _settings_device(challenge) or enrolling or not is_enrolled(user, row):
        # A settings challenge only enrolls; it is never a second sign-in on its grant.
        return False, None, None
    from apps.accounts.mfa_challenge_factors import verify
    method = verify(user, row, challenge, request, factor=factor, code=code, webauthn=webauthn)
    return method is not None, method, None


def _refusal(challenge, factor):
    from rest_framework.exceptions import ValidationError
    if challenge.context.get("purpose") == PURPOSE_RISK:
        return ValidationError({"detail": gettext("That code is not right or has expired."), "code": LOGIN_CODE_INVALID})
    if factor == FACTOR_PASSKEY:
        return ValidationError({"detail": gettext("The passkey could not be verified. Try again."), "code": PASSKEY_FAILED})
    return AuthenticationFailed(gettext("Invalid or expired MFA challenge."))


def _finish(raw, code, request, *, enrolling, factor=None, webauthn=None):
    refusal = None
    result = None
    with transaction.atomic():
        challenge, user, row = _locked(raw, request, issuing=True)
        risk = challenge.context.get("purpose") == PURPOSE_RISK
        if not risk:
            assert_available(user)
        valid, method, codes = _verify(challenge, user, row, request, code=code, enrolling=enrolling,
                                       factor=factor, webauthn=webauthn)
        if not valid:
            challenge.attempts += 1
            challenge.save(update_fields=["attempts"])
            audit_events.record_auth_event(user, "auth.login_code_failed" if risk else "auth.mfa_failed", target=user)
            if risk:
                from apps.accounts.login_code_flow import note_wrong_code
                note_wrong_code(user)
            refusal = (not risk and not enrolling and mfa_hold.refusal(row, factor, code)
                       or _refusal(challenge, factor))
        else:
            if risk:
                user._mfa_source = EMAIL_CODE  # proves the mailbox, never a second factor
            else:
                stamp(user, row, method)
            # Context is server-owned; callers cannot widen the login's surface or device.
            from apps.accounts.mfa_sessions import issue_session, record_completed_sign_in
            result = issue_session(user, challenge.context, request)
            if codes is not None:
                result["recovery_codes"] = codes
            record_completed_sign_in(user, challenge.context, request, result)
            challenge.consumed_at = timezone.now()
            challenge.pending_secret = ""
            challenge.save(update_fields=["consumed_at", "pending_secret"])
            audit_events.record_auth_event(user, "auth.mfa_verified", target=user)
    if refusal is not None:
        from apps.accounts.security_signals import send_login_refused
        send_login_refused(request, user, "login_code_invalid" if risk else "mfa_failed")
        raise refusal
    return result
