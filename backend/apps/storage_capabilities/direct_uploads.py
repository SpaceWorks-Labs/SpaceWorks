"""Deployment admission for writers that sign their own upload URL (aud-security P2-F30).

`presign_upload` both admits and signs. Saved resumes, staged form files, event submissions, payout attachments
and certificate artwork sign an exact-size upload it does not offer, so they sign themselves -- after asking here first:
the same r2.dev, capability and size refusals, the managed lease a capture waits for, and the free-profile byte debt.
"""

from contextlib import contextmanager, nullcontext
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction

from .contracts import CapabilityError
from .presigning import _upload_method, require_drained_ttl
from .runtime import assert_capability, capabilities_and_state


@contextmanager
def direct_upload(signing_client, *, backend_client, bucket, key, max_bytes, ttl, method="post"):
    """Admit one browser-writable URL; sign it inside the block so a failed signer keeps no reservation."""
    require_drained_ttl(ttl)
    endpoint = str(getattr(getattr(signing_client, "meta", None), "endpoint_url", "") or "")
    host = urlsplit(endpoint).hostname or ""
    if host == "r2.dev" or host.endswith(".r2.dev"):
        raise CapabilityError("storage_presign_requires_api_endpoint")
    free = getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free"
    contract, state = capabilities_and_state(backend_client, bucket, required=True, role="private")
    if contract is not None:
        contract.validate_upload_limit(max_bytes)
        if method == "multipart":
            assert_capability(contract, state, "multipart")
        else:
            _upload_method(contract, state, method)
            if method == "post" and free and contract.versioning != "never_versioned":
                raise CapabilityError("storage_free_replayable_post_refused")
    if getattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "host") == "managed":
        from apps.backup.managed.presigns import register_presign
        register_presign(ttl)
    with transaction.atomic() if free else nullcontext():
        reservation = _reserve(backend_client, bucket=bucket, key=key, max_bytes=max_bytes, ttl=ttl) if free else None
        yield
        if reservation is not None:
            from apps.operations.cloud_quotas.storage import cover_upload_authorization
            cover_upload_authorization(reservation, ttl=ttl)


def _reserve(client, *, bucket, key, max_bytes, ttl):
    """One byte debt per staging key: signing the same file (or its next parts) again renews it."""
    from apps.operations.cloud_quotas.storage import identity_for, object_digest, reserve_upload
    from apps.operations.models import CloudObjectReservation

    signed_before = CloudObjectReservation.objects.filter(
        pk=object_digest(identity_for(client, bucket), key), state="reserved", server_owned=False).exists()
    return reserve_upload(client, bucket=bucket, key=key, max_bytes=max_bytes, ttl=ttl, renew=signed_before)
