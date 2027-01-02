"""Retention for rows an anonymous caller can create, and for dead refresh tokens."""

import logging

from apps.operations.cloud_jobs import bounded

logger = logging.getLogger(__name__)


def _unreferenced(model, rows):
    """Keep every row something still points at (grants and restore intents are PROTECT)."""
    for relation in model._meta.related_objects:
        field = relation.field
        rows = rows.exclude(pk__in=relation.related_model._base_manager.filter(
            **{f"{field.name}__isnull": False}).values(field.attname))
    return rows


def purge_anonymous_auth_rows(now, cutoff):
    """Delete long-expired nonces and attestation challenges, and every expired refresh token."""
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    from apps.accounts.models_devices import DeviceAttestationChallenge
    from apps.accounts.models_social import SocialLoginNonce

    deleted = {}
    # Nonces first: they point at attestation challenges.
    targets = (
        (SocialLoginNonce, lambda: _unreferenced(SocialLoginNonce, SocialLoginNonce.objects.filter(expires_at__lt=cutoff))),
        (DeviceAttestationChallenge, lambda: _unreferenced(
            DeviceAttestationChallenge, DeviceAttestationChallenge.objects.filter(expires_at__lt=cutoff))),
        # An expired token is refused on `exp`; its blacklist row goes with it.
        (OutstandingToken, lambda: OutstandingToken.objects.filter(expires_at__lt=now)),
    )
    for model, rows in targets:
        label = model._meta.label
        try:
            count, _ = bounded.delete(rows(), label)
            deleted[label] = count
        except Exception:
            logger.exception("auth_challenge_purge_failed", extra={"model": label})
            deleted[label] = 0
    return deleted
