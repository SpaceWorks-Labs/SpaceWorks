"""The time one export run may take."""

from django.conf import settings


def run_seconds(fidelity):
    """How long one run may take. A space move first waits, frozen, until old upload addresses have ended."""
    seconds = settings.DATA_EXPORT_DEADLINE_SECONDS
    if fidelity == "PORTABLE":
        seconds += settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS
    return seconds
