"""Superadmin inbox notice for a hosting payment whose amount or currency did not match its invoice."""
import logging
from uuid import NAMESPACE_URL, uuid5

from django.db import transaction
from django.utils.translation import gettext

logger = logging.getLogger(__name__)
EVENT = "hosting_invoice_payment_mismatch"


def _tell_after_deletion(invoice, reference):
    from .billing_notices import notify

    try:
        notify(invoice, "refund_failed", slot=f"after-delete:{reference}")
    except Exception as exc:  # the recorded payment stands; platform billing shows it
        logger.error("hosting_mismatch_notice_missing_space", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__,
            "makerspace_id_snapshot": invoice.makerspace_id_snapshot,
        })


def notify_superadmins(invoice, reference):
    """One inbox row per superadmin per (invoice, provider reference); a retry hits the unique event_key.

    Fail-safe: a savepoint contains any failure so the audit write and the webhook response are unaffected.
    """
    if invoice.makerspace_id is None:  # no inbox belongs to a deleted space: the operators get the mail
        _tell_after_deletion(invoice, reference)
        return
    try:
        from apps.accounts.models import User
        from apps.accounts.platform_authority import is_platform_superadmin
        from apps.notifications.models_inbox import NotificationInboxRow
        from apps.managed_hosting.availability import plans_enabled
        from apps.tenant_migration.gate_runtime import tenant_write
        from django.db.models import Q
        with transaction.atomic(), tenant_write(invoice.makerspace_id):
            # The admin lookup runs INSIDE the savepoint: a DB error here must roll back to it, never poison the
            # caller's (settle's) outer transaction.
            admins = [u for u in User.objects.filter(
                Q(is_superuser=True) | Q(role=User.Role.SUPERADMIN), is_active=True, is_tenant_dump_stub=False,
                retired_at__isnull=True, merged_into__isnull=True) if is_platform_superadmin(u)]
            summary = gettext("A payment for hosting invoice %(number)s did not match its amount or "
                              "currency. The invoice stays open; reconcile it by hand.") % {"number": invoice.number}
            if not plans_enabled():  # the billing screen with the refund button is hidden
                summary += " " + gettext("Hosting billing is switched off, so check or refund this payment "
                                         "in the payment provider's dashboard.")
            for user in admins:
                NotificationInboxRow.objects.get_or_create(
                    makerspace_id=invoice.makerspace_id, user=user,
                    event_key=uuid5(NAMESPACE_URL, f"hosting-mismatch:{invoice.pk}:{reference}:{user.pk}"),
                    defaults={"feature": "api_access", "event": EVENT,
                              "title": gettext("Hosting payment needs reconciling"),
                              "summary": summary,
                              "link": "/admin/platform-spaces"})
    except Exception:
        logger.warning("hosting_mismatch_notice_failed", extra={"hosting_invoice_id": getattr(invoice, "pk", None)})
