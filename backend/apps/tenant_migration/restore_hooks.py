"""Restore seams must clear copied download bearers before a download route is added."""

from apps.tenant_migration.models import TenantDumpCapture
from apps.data_export.constants import CLEARED_DOWNLOAD_BEARER

# A dump capture has no record of who a download link was issued to; only the space export does.
CLEARED_CAPTURE_BEARER = {
    name: value for name, value in CLEARED_DOWNLOAD_BEARER.items() if name != "download_issued_to"
}


def invalidate_download_tokens_after_restore(*, using="default"):
    """Restore hook: copied bearer digests must never remain usable."""
    return TenantDumpCapture.objects.using(using).exclude(download_token_digest="").update(
        **CLEARED_CAPTURE_BEARER
    )


def strip_download_bearer(fixture):
    return {**fixture, "fields": {**fixture["fields"], **CLEARED_CAPTURE_BEARER}}
