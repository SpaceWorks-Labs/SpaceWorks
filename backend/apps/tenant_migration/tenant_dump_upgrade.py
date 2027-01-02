"""Keep unfinished captures available to the release that recorded their catalog."""

from django.core.management import CommandError
from django.db import DEFAULT_DB_ALIAS

from apps.backup.capture_managers import every_row


def require_compatible_capture_catalogs(sender, *, apps, using, plan=None, **kwargs):
    if using != DEFAULT_DB_ALIAS or (plan and all(backwards for _migration, backwards in plan)):
        return
    try:
        capture = apps.get_model("tenant_migration", "TenantDumpCapture")
    except LookupError:
        return
    from .tenant_dump_catalog import CATALOG_SCHEMA_SHA256

    blocked = list(every_row(capture).using(using).filter(
        status__in=("requested", "capturing", "captured", "deriving"),
    ).exclude(catalog_digest=CATALOG_SCHEMA_SHA256).order_by("pk").values_list("pk", flat=True))
    if blocked:
        ids = ", ".join(str(pk) for pk in blocked)
        raise CommandError(
            "Pause new tenant dump capture requests and finish these captures on their original release "
            f"before migrating: {ids}."
        )
