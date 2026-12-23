from django.db import transaction
from apps.accounts.models import User


def blacklist_live_tokens(user):
    """Blacklist the refresh tokens that could still be used; expired ones cannot."""
    from django.utils import timezone
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    live = list(OutstandingToken.objects.filter(
        user=user, expires_at__gt=timezone.now(), blacklistedtoken__isnull=True))
    BlacklistedToken.objects.bulk_create([BlacklistedToken(token=token) for token in live], ignore_conflicts=True)
    return len(live)


@transaction.atomic
def blacklist_outstanding_tokens(user, *, keep_grant=None):
    """Revoke every session. `keep_grant` survives, but only with its refresh families
    revoked, so the caller can re-issue tokens on it (native MFA enrollment)."""
    User.objects.select_for_update(no_key=True).get(pk=user.pk)
    # Invalidate every refresh token issued before a password rotation so old
    # sessions cannot persist after the credential changes.
    blacklist_live_tokens(user)

    # Password changes/resets are global credential invalidation events. Native
    # access tokens are checked against their grant on every request, so revoke
    # those grants as well instead of waiting for their short JWT lifetime.
    from apps.accounts.models_devices import DeviceGrant

    for grant in DeviceGrant.objects.filter(
        user=user, status=DeviceGrant.Status.ACTIVE
    ):
        if keep_grant is not None and grant.pk == keep_grant.pk:
            for family in grant.refresh_families.filter(revoked_at__isnull=True):
                blacklist_device_family(family)
            continue
        revoke_device_grant(grant)


@transaction.atomic
def blacklist_device_family(family, *, revoke_grant=False, reuse=False):
    """Revoke a native refresh family and blacklist every persisted refresh JTI."""
    from django.utils import timezone
    from rest_framework_simplejwt.token_blacklist.models import (
        BlacklistedToken,
        OutstandingToken,
    )

    from apps.accounts.models_devices import DeviceGrant

    User.objects.select_for_update(no_key=True).get(pk=family.user_id)
    now = timezone.now()
    updates = {"revoked_at": now}
    if reuse:
        updates["reuse_detected_at"] = now
    type(family).objects.filter(pk=family.pk).update(**updates)
    family.revoked_at = now
    if reuse:
        family.reuse_detected_at = now
    jt_is = list(family.tokens.values_list("jti", flat=True))
    for token in OutstandingToken.objects.filter(jti__in=jt_is):
        BlacklistedToken.objects.get_or_create(token=token)
    family.tokens.filter(jti__in=jt_is).update(blacklisted_at=now)
    if revoke_grant:
        DeviceGrant.objects.filter(pk=family.grant_id).update(
            status=DeviceGrant.Status.REVOKED, revoked_at=now
        )


@transaction.atomic
def revoke_device_grant(grant):
    from django.utils import timezone

    from apps.accounts.models_devices import DeviceGrant

    User.objects.select_for_update(no_key=True).get(pk=grant.user_id)
    now = timezone.now()
    # Never rewrite the stamp of a grant that already ended: revoked_at is the evidence of when.
    DeviceGrant.objects.filter(pk=grant.pk).exclude(status=DeviceGrant.Status.REVOKED).update(
        status=DeviceGrant.Status.REVOKED, revoked_at=now
    )
    for family in grant.refresh_families.filter(revoked_at__isnull=True):
        blacklist_device_family(family)
    try:
        from apps.integrations.models_push import PushDevice

        PushDevice.objects.filter(device_grant=grant, active=True).update(
            active=False, invalidated_at=now
        )
    except (ImportError, LookupError):
        pass
