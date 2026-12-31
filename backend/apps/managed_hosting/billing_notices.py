"""Platform-owned hosting invoice notices and civil-date reminders (decision 605(b))."""
import logging
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.integrations.notification_sources import NotificationSource
from .availability import plans_enabled
from .billing_contacts import authorized
from .hosting_type import hosted_q, hosting_active, is_hosted
from .models import HostingInvoice

logger = logging.getLogger(__name__)
SOURCE = "platform.hosting_invoice"
ACTION = "platform.hosting_invoice_notice"
KINDS = ("issued", "paid", "voided", "due_soon", "overdue", "refund_failed", "payment_failed", "refund_made")
# A refund of an extra payment that the provider refused after first accepting it: what is true for each side.
REFUND_FAILED_PAYER = gettext_noop("A refund of an extra payment on hosting invoice {number} did not go through, "
                                   "so that money has not been returned yet. Contact the platform operator.")
REFUND_FAILED_OPERATOR = gettext_noop("Platform billing: the refund of an extra payment on hosting invoice "
                                      "{number} failed. Open platform billing and send it again.")
# The provider shows no refund an hour after it was sent: it may still arrive, so nothing is called failed.
REFUND_UNCONFIRMED_PAYER = gettext_noop("The payment provider shows no refund of the extra payment on hosting "
    "invoice {number} so far. It may still arrive. If it does not, contact the platform operator.")
REFUND_UNCONFIRMED_OPERATOR = gettext_noop("Platform billing: the payment provider shows no refund of the extra "
    "payment on hosting invoice {number} so far. It may still arrive. Check the payment at the provider, or "
    "send the same request again from platform billing.")
UNCONFIRMED_LABEL = gettext_noop("refund not confirmed yet")
REFUND_UNREADABLE_PAYER = gettext_noop("The refund of an extra payment on hosting invoice {number} could not be "
    "checked with the payment provider. If the money does not arrive, contact the platform operator.")
REFUND_UNREADABLE_OPERATOR = gettext_noop("Platform billing: the payment provider could not be asked about the "
    "refund of an extra payment on hosting invoice {number} for a day. Check the payment at the provider and the "
    "billing keys.")
REFUND_PARTIAL_PAYER = gettext_noop("Only part of the extra payment on hosting invoice {number} has been refunded "
    "so far. Contact the platform operator about the rest.")
REFUND_PARTIAL_OPERATOR = gettext_noop("Platform billing: part of the extra payment on hosting invoice {number} "
    "was refunded by hand at the payment provider. Refund the rest there.")
PARTIAL_LABEL = gettext_noop("refunded in part")
# With hosting billing off the screen is hidden: the operator is sent to the provider instead.
REFUND_OFF_OPERATOR = gettext_noop("Platform billing: the refund of an extra payment on hosting invoice {number} "
    "is not complete. Hosting billing is switched off, so check or refund this payment in the payment provider's "
    "dashboard.")
REFUND_HELD_OPERATOR = gettext_noop("Platform billing: a space was not deleted as scheduled because an extra payment "
    "on hosting invoice {number} is not settled. Refund it, or delete the space yourself and confirm that you settle "
    "it outside the app.")
HELD_LABEL = gettext_noop("deletion waiting")
REFUND_MADE = gettext_noop("The refund of an extra payment on hosting invoice {number} has now gone through. "
    "Nothing more is needed.")
# Slot marker: (payer's text, operator's text, subject label). Any other refund slot is a failed refund.
REFUND_WORDING = {
    "refund-unconfirmed": (REFUND_UNCONFIRMED_PAYER, REFUND_UNCONFIRMED_OPERATOR, UNCONFIRMED_LABEL),
    "refund-unreadable": (REFUND_UNREADABLE_PAYER, REFUND_UNREADABLE_OPERATOR, UNCONFIRMED_LABEL),
    "refund-partial": (REFUND_PARTIAL_PAYER, REFUND_PARTIAL_OPERATOR, PARTIAL_LABEL),
    "refund-held": (REFUND_HELD_OPERATOR, REFUND_HELD_OPERATOR, HELD_LABEL),  # operators only
}
# A delayed bank payment that did not go through: for the space's billing contacts only.
PAYMENT_FAILED = gettext_noop("A payment of hosting invoice {number} did not go through, so the invoice is still "
                              "unpaid. Sign in and pay it again.")
SUBJECT = gettext_noop("Hosting invoice {number}: {kind}")
BODY = gettext_noop("Hosting invoice {number}: {amount} {currency}. Due: {due_on}. Sign in to review billing.")
LABELS = {"issued": gettext_noop("issued"), "paid": gettext_noop("paid"), "voided": gettext_noop("voided"),
          "due_soon": gettext_noop("due soon"), "overdue": gettext_noop("overdue"),
          "refund_failed": gettext_noop("refund failed"), "payment_failed": gettext_noop("payment did not go through"),
          "refund_made": gettext_noop("refund made")}


def _wording(receipt):
    """(payer's text, operator's text, subject label) of a failed or unfinished refund notice."""
    marker = receipt.meta["revision"].split(":")[1] if receipt else ""
    return REFUND_WORDING.get(marker, (REFUND_FAILED_PAYER, REFUND_FAILED_OPERATOR, LABELS["refund_failed"]))


def _told_before(invoice_id, reference):
    """Who was told this refund is missing."""
    rows = AuditLog.objects.filter(action=ACTION, target_type="managed_hosting.hostinginvoice",
                                   target_id=str(invoice_id), meta__kind="refund_failed")
    return {pk for meta in rows.values_list("meta", flat=True)
            if f":{reference}:" in meta["revision"] for pk in meta["manager_ids"]}


def recipients(invoice):
    from apps.makerspaces.models import MakerspaceMembership
    operators = set(User.objects.filter(is_superuser=True, is_active=True, access_status="active",
        retired_at__isnull=True, is_tenant_dump_stub=False).values_list("pk", flat=True))
    if not invoice.makerspace_id:  # a deleted space has no managers left, and no notification policy
        return set(), operators
    rows = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.all(), makerspace_id=invoice.makerspace_id)
    ids = set(rows.filter(status="active", assigned_role__slug="space_manager",
        user__is_active=True, user__access_status="active", user__is_tenant_dump_stub=False)
        .values_list("user_id", flat=True))
    # An operator-specified contact must still hold current authority in this space.
    for user in User.objects.filter(pk__in=invoice.billing_contact_ids, is_active=True, access_status="active"):
        if authorized(user, invoice.makerspace_id):
            ids.add(user.pk)
    return ids, operators


def _space_told(invoice):
    return bool(plans_enabled() and invoice.makerspace_id and is_hosted(invoice.makerspace_id))


def _live(invoice, kind):
    # The money of a failed refund is the platform's: its operator hears of it with plans off or the space gone.
    if kind != "refund_failed" and not _space_told(invoice):
        return False
    if kind in ("refund_failed", "refund_made"):  # extra money exists only on a closed invoice
        return invoice.status != "open"
    expected = "paid" if kind == "paid" else "void" if kind == "voided" else "open"
    return invoice.status == expected


def notify(invoice, kind, *, slot=None):
    if not plans_enabled() and kind != "refund_failed":
        return None
    if kind not in KINDS:
        raise ValueError("Unknown invoice notice")
    with transaction.atomic():
        lock_makerspaces((invoice.makerspace_id,), role="lock_only", for_pii=True)
        row = HostingInvoice.objects.select_for_update().get(pk=invoice.pk)
        if not _live(row, kind):
            return None
        revision = f"{row.due_on}:{slot or kind}"
        existing = AuditLog.objects.filter(action=ACTION, target_type="managed_hosting.hostinginvoice",
            target_id=str(row.pk), meta__revision=revision).first()
        if existing:
            return existing
        managers, operators = recipients(row)
        if not _space_told(row) or str(slot).startswith("refund-held:"):
            managers = set()
        if kind == "payment_failed":  # the payer's side only
            operators = set()
        if kind == "refund_made":  # closes the story for those who were told the money was missing
            managers, operators = managers & _told_before(row.pk, slot.split(":")[1]), set()
            if not managers:  # nobody was told it was missing
                return None
        receipt = audit.record(None, ACTION, target=row, meta={"kind": kind, "revision": revision,
            "makerspace_id": row.makerspace_id, "manager_ids": sorted(managers), "operator_ids": sorted(operators),
            "skip_reason": "" if managers or operators else "no_authorized_recipients"})
        from apps.integrations.platform_mail_intents import queue
        from apps.integrations.notification_outbox import emit
        for user in User.objects.filter(pk__in=managers | operators):
            queue(receipt, user, source_kind=SOURCE, stream="platform", event="hosting_invoice_" + kind)
            if user.pk in managers:
                emit(makerspace=row.makerspace, recipient=user, feature="api_access", stream="platform",
                    event="hosting_invoice_" + kind, audience="staff", source_kind=SOURCE,
                    source_id=str(row.pk), revision=revision, subject=row,
                    dedup_key=f"hosting-invoice:{receipt.pk}:{user.pk}", context={"receipt_id": receipt.pk})
        return receipt


def _receipt(receipt_id):
    return AuditLog.objects.filter(pk=receipt_id, action=ACTION).first()


def eligible(envelope):
    receipt = _receipt(envelope.context.get("receipt_id"))
    row = HostingInvoice.objects.filter(pk=envelope.source_id, makerspace_id=envelope.makerspace_id).first()
    return bool(receipt and row and receipt.target_id == str(row.pk) and _live(row, receipt.meta["kind"]) and _space_told(row)
        and receipt.meta["revision"].startswith(str(row.due_on) + ":")
        and envelope.recipient_id in receipt.meta["manager_ids"]
        and envelope.recipient_id in recipients(row)[0])


def render(envelope):
    text = gettext("Sign in to review your hosting invoice.")
    if envelope.event == "hosting_invoice_refund_failed":
        number = HostingInvoice.objects.filter(pk=envelope.source_id).values_list("number", flat=True).first()
        wording = _wording(_receipt(envelope.context.get("receipt_id")))
        text = gettext(wording[0]).format(number=number)
    elif envelope.event == "hosting_invoice_refund_made":
        number = HostingInvoice.objects.filter(pk=envelope.source_id).values_list("number", flat=True).first()
        text = gettext(REFUND_MADE).format(number=number)
    elif envelope.event == "hosting_invoice_payment_failed":
        number = HostingInvoice.objects.filter(pk=envelope.source_id).values_list("number", flat=True).first()
        text = gettext(PAYMENT_FAILED).format(number=number)
    return {"subject": gettext("Hosting billing update"), "text": text,
            "link": f"/m/{envelope.makerspace.slug}/admin/usage?invoice={envelope.source_id}"}


def prepare(log):
    receipt = _receipt(log.source_id)
    if receipt is None:
        return False
    row = HostingInvoice.objects.filter(pk=receipt.target_id).first()
    if (row is None or not _live(row, receipt.meta["kind"])
            or not receipt.meta["revision"].startswith(str(row.due_on) + ":")):
        return False
    managers, operators = recipients(row)
    if not _space_told(row):
        managers = set()
    allowed = (managers & set(receipt.meta["manager_ids"])) | (operators & set(receipt.meta["operator_ids"]))
    user = User.objects.filter(pk=log.recipient_id, email_verified_at__isnull=False).first()
    if log.recipient_id not in allowed or user is None or not user.email:
        return False
    from apps.payments.currencies import supported_minor_unit_exponent
    from apps.integrations.delivery_content import render as mail_content
    from config.locale_resolution import override_for
    from .models import PlatformHostingBillingSettings
    exponent = supported_minor_unit_exponent(row.currency)
    values = {"number": row.number, "currency": row.currency,
        "amount": format(Decimal(row.amount_minor) / 10 ** exponent, f".{exponent}f"), "due_on": str(row.due_on)}
    configured = PlatformHostingBillingSettings.load().notice_templates
    variant = "operator" if user.pk in operators else "tenant"
    templates = configured.get(variant, configured).get(receipt.meta["kind"], {})
    with override_for(user=user):
        values["kind"] = gettext(LABELS[receipt.meta["kind"]])
        if receipt.meta["kind"] == "payment_failed":
            mail_content(log, to_email=user.email, subject=gettext(SUBJECT).format(**values),
                         text_body=gettext(PAYMENT_FAILED).format(**values))
            return True
        if receipt.meta["kind"] == "refund_failed":  # no configured wording and no amount: the invoice's is not the refund's
            payer, operator, label = _wording(receipt)
            wording = operator if variant == "operator" else payer
            if variant == "operator" and not plans_enabled() and operator != REFUND_HELD_OPERATOR:
                wording = REFUND_OFF_OPERATOR
            values["kind"] = gettext(label)
            mail_content(log, to_email=user.email, subject=gettext(SUBJECT).format(**values),
                         text_body=gettext(wording).format(**values))
            return True
        if receipt.meta["kind"] == "refund_made":
            mail_content(log, to_email=user.email, subject=gettext(SUBJECT).format(**values),
                         text_body=gettext(REFUND_MADE).format(**values))
            return True
        mail_content(log, to_email=user.email, subject=templates.get("subject", gettext(SUBJECT)).format(**values),
            text_body=templates.get("body", gettext("Platform billing: hosting invoice {number}: {amount} {currency}. "
                "Due: {due_on}. Open platform billing to review.") if variant == "operator" else gettext(BODY)).format(**values))
    return True


def sweep(now=None):
    if not plans_enabled() or not hosting_active():
        return 0
    now = now or timezone.now()
    count = 0
    from apps.operations.cloud_jobs import bounded
    from apps.operations.sweep_isolation import keep_going
    rows = HostingInvoice.objects.select_related("makerspace").filter(
        hosted_q(), status="open", makerspace__isnull=False,
    )
    for row in bounded.page(rows, "hosting_invoice_notices"):
        try:
            zone = ZoneInfo(row.makerspace.timezone)
        except (ValueError, ZoneInfoNotFoundError):
            logger.warning("hosting_invoice_timezone_invalid", extra={"makerspace_id": row.makerspace_id})
            continue
        today = now.astimezone(zone).date()
        days = (row.due_on - today).days
        # A missed hourly tick catches up only the latest applicable milestone.
        # Never send an obsolete stack of reminders after a worker outage.
        created_day = row.created_at.astimezone(zone).date()
        existed_for_week = (row.due_on - created_day).days >= 7
        existed_for_tomorrow = (row.due_on - created_day).days >= 1
        if days in (7, 1) or 1 < days < 7 and existed_for_week or days == 0 and existed_for_tomorrow:
            lead = 1 if days <= 1 else 7
            with keep_going("hosting_invoice_due_soon", invoice_id=row.pk):
                count += int(notify(row, "due_soon", slot=f"due:{lead}") is not None)
        elif days < 0:
            milestone = max(offset for offset in (1, 8, 15, 22, 29) if offset <= -days)
            with keep_going("hosting_invoice_overdue", invoice_id=row.pk):
                count += int(notify(row, "overdue", slot=f"overdue:{milestone}") is not None)
    return count


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_mail
    from apps.integrations.notification_sources import register_source
    register_mail(SOURCE, DeliverySource(prepare, digestible=False))
    register_source(SOURCE, NotificationSource(eligible, render))
