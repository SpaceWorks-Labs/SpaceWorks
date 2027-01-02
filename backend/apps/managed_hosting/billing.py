"""Hosting billing per space (#187A): recorded invoices, offline receipts, void, and the
non-payment enforcement that only runs when the superadmin turned it on.

Money never moves here: an invoice is a record of what the space owes the platform, a
receipt records money the platform already received (offline, or through a checkout
the payer opened). Every write is superadmin-only (the online settlement is the
provider's signed callback) and audited at platform level and in the space.
"""

import json
from contextlib import suppress

from django.utils.translation import gettext
from django.db import connection, transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_audited_rows, lock_makerspace_rows
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.lifecycle_authority import require_platform_superadmin
from apps.space_controls.errors import SpaceControlConflict

from .availability import require_plans_enabled
from .models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings

OVERDUE_REASON = ("A hosting invoice for this space is overdue. Pay it, or contact the platform operator, "
                  "to end read-only mode.")


def _number():
    # The per-space row lock does not serialize two DIFFERENT spaces; without this the second invoice reads
    # the same highest number and dies on the unique constraint (a 500 for the superadmin).
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ["hosting-invoice-number"])
    year = timezone.now().year
    last = HostingInvoice.objects.filter(number__startswith=f"SWH-{year}-").aggregate(top=Max("number"))["top"]
    sequence = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"SWH-{year}-{sequence:05d}"


def create_invoice(actor, data, *, operation_key=""):
    require_platform_superadmin(actor)
    require_plans_enabled()
    with transaction.atomic():
        space = lock_makerspace_rows((data['makerspace_id'],), role="lock_only").first()
        if space is None:
            raise ValidationError({"makerspace_id": gettext("Choose an existing makerspace.")})
        if type(data["amount_minor"]) is not int or not 1 <= data["amount_minor"] <= 2147483647:
            raise ValidationError({"amount_minor": gettext("Enter a positive amount within the supported range.")},
                                  code="max_value")
        if len(operation_key) > 64:
            raise ValidationError({"code": "idempotency_key_invalid", "detail": gettext("The operation ID is too long.")})
        meta = {}
        if operation_key:
            digest = salted_hmac("managed_hosting.invoice_operation", operation_key, algorithm="sha256").hexdigest()
            payload = json.dumps(data, sort_keys=True, default=str)
            fingerprint = salted_hmac("managed_hosting.invoice_payload", payload, algorithm="sha256").hexdigest()
            receipt = AuditLog.objects.filter(
                actor=actor, makerspace=space, action="managed_hosting.invoice_created", meta__operation=digest,
            ).first()
            if receipt is not None:
                if receipt.meta["fingerprint"] != fingerprint:
                    raise SpaceControlConflict("idempotency_conflict", gettext("This operation ID was already used."))
                invoice = HostingInvoice.objects.filter(pk=receipt.target_id, makerspace=space).first()
                if invoice is None:
                    raise NotFound()
                return invoice
            meta.update(operation=digest, fingerprint=fingerprint)
        from .hosting_type import require_hosted
        require_hosted(space)  # decision 236: hosting billing is for hosted spaces only
        from apps.accounts.models import User
        from .billing_contacts import authorized
        contacts = data.get("billing_contact_ids", [])
        if not isinstance(contacts, list) or len(contacts) > 50 or any(type(pk) is not int or pk < 1 for pk in contacts):
            raise ValidationError({"billing_contact_ids": gettext("Choose authorized billing contacts for this space.")})
        users = list(User.objects.filter(pk__in=contacts, is_active=True, access_status="active", is_tenant_dump_stub=False))
        if len(users) != len(set(contacts)) or any(not authorized(user, space.pk) for user in users):
            raise ValidationError({"billing_contact_ids": gettext("Choose authorized billing contacts for this space.")})
        from .enforcement import _assignment
        assignment = _assignment(space)
        row = HostingInvoice.objects.create(
            number=_number(), makerspace=space, makerspace_id_snapshot=space.pk, makerspace_name=space.name,
            plan=assignment.plan if assignment else None, description=data["description"],
            amount_minor=data["amount_minor"], currency=data["currency"].upper(), due_on=data["due_on"], billing_contact_ids=sorted(set(contacts)),
            period_start=data.get("period_start"), period_end=data.get("period_end"), created_by=actor)
        audit.record(actor, "managed_hosting.invoice_created", makerspace=space, target=row,
                     meta={**meta, "amount_minor": row.amount_minor, "currency": row.currency, "due_on": str(row.due_on)})
        from .billing_notices import notify
        notify(row, "issued")
    return row


def _settle(invoice, *, method, reference, received_on, amount_minor, note, actor):
    HostingInvoiceReceipt.objects.create(invoice=invoice, method=method, reference=reference[:200],
                                         received_on=received_on, amount_minor=amount_minor,
                                         note=note[:300], recorded_by=actor)
    invoice.status, invoice.paid_at = HostingInvoice.Status.PAID, timezone.now()
    invoice.save(update_fields=["status", "paid_at"])
    audit.record(actor, "managed_hosting.invoice_paid", makerspace=invoice.makerspace, target=invoice,
                 meta={"method": method, "amount_minor": amount_minor})
    from .billing_notices import notify
    notify(invoice, "paid")
    if invoice.makerspace_id:
        transaction.on_commit(lambda: lift_if_settled(invoice.makerspace_id), robust=True)


def record_payment(actor, invoice_id, *, method, reference, received_on, note="", close_open_page=False):
    require_platform_superadmin(actor)
    require_plans_enabled()
    if method.startswith("online_"):
        raise ValidationError({"method": gettext("Online payments are recorded by the provider's callback.")})
    with transaction.atomic():
        invoice = lock_audited_rows(HostingInvoice.objects.filter(pk=invoice_id), role="lock_only", for_pii=True).first()
        if invoice is None:
            raise NotFound()
        if invoice.status != HostingInvoice.Status.OPEN:
            raise SpaceControlConflict("invoice_not_open", gettext("Only an open invoice can be marked paid."))
        if _has_page(invoice) and not close_open_page:
            raise SpaceControlConflict("checkout_open", gettext(
                "An online payment page is open for this invoice, so money may still arrive through it. "
                "Confirm to close the page and record this payment."))
        _settle(invoice, method=method, reference=reference, received_on=received_on,
                amount_minor=invoice.amount_minor, note=note, actor=actor)
        _clear_checkout(invoice, actor)
    return invoice


def void(actor, invoice_id, reason):
    require_platform_superadmin(actor)
    require_plans_enabled()
    reason = str(reason or "").strip()
    if not 3 <= len(reason) <= 300:
        raise ValidationError({"reason": gettext("Give a reason of 3 to 300 characters.")})
    with transaction.atomic():
        invoice = lock_audited_rows(HostingInvoice.objects.filter(pk=invoice_id), role="lock_only", for_pii=True).first()
        if invoice is None:
            raise NotFound()
        if invoice.status != HostingInvoice.Status.OPEN:
            raise SpaceControlConflict("invoice_not_open", gettext("Only an open invoice can be voided."))
        invoice.status, invoice.voided_at, invoice.void_reason = HostingInvoice.Status.VOID, timezone.now(), reason
        invoice.save(update_fields=["status", "voided_at", "void_reason"])
        _clear_checkout(invoice, actor)
        audit.record(actor, "managed_hosting.invoice_voided", makerspace=invoice.makerspace, target=invoice, meta={})
        from .billing_notices import notify
        notify(invoice, "voided")
    if invoice.makerspace_id:
        transaction.on_commit(lambda: lift_if_settled(invoice.makerspace_id), robust=True)
    return invoice


def restore_checkout_marker(invoice, marker, handle=""):
    from apps.tenant_migration.gate_errors import SourceMigrationGateError

    rows = HostingInvoice.objects.filter(pk=invoice.pk, makerspace_id=invoice.makerspace_id,
                                         status=HostingInvoice.Status.OPEN, provider_session_id=marker)
    try:
        with transaction.atomic():
            current = lock_audited_rows(rows, role="write").first()
            return bool(current and rows.update(provider_session_id=handle))
    except (SourceMigrationGateError, NotFound):
        return False  # The marker expires if the tenant becomes unavailable.


def _has_page(invoice):
    from .online import PENDING

    return bool(invoice.provider_session_id) and not invoice.provider_session_id.startswith(PENDING)


def _clear_checkout(invoice, actor):
    if not invoice.provider_session_id:
        return
    handle, has_page = invoice.provider_session_id, _has_page(invoice)
    invoice.provider_session_id = ""
    if has_page:  # kept until the provider confirms the close
        invoice.unclosed_pages = [*invoice.unclosed_pages, [invoice.provider, handle]]
    invoice.save(update_fields=["provider_session_id", "unclosed_pages"])
    if has_page:
        transaction.on_commit(lambda: close_checkout(invoice, invoice.provider, handle, actor), robust=True)


def close_checkout(invoice, provider, handle, actor, *, settings_row=None):
    from .unclosed_pages import close_page, forget, remember

    if close_page(settings_row or PlatformHostingBillingSettings.load(), provider, handle):
        forget(invoice.pk, provider, handle)
        return
    remember(invoice.pk, provider, handle)
    audit.record(actor, "managed_hosting.invoice_checkout_close_failed", makerspace=invoice.makerspace,
                 target=invoice, meta={"provider": provider})


def overdue_q(today, grace_days):
    from datetime import timedelta
    return {"status": HostingInvoice.Status.OPEN, "due_on__lt": today - timedelta(days=grace_days)}


def is_overdue(invoice, today=None):
    today = today or timezone.localdate()
    return invoice.status == HostingInvoice.Status.OPEN and invoice.due_on < today


def lift_if_settled(makerspace_id):
    """End payment-overdue read-only once nothing is overdue past the grace period."""
    return _reconcile_overdue(makerspace_id, timezone.localdate(), allow_enforce=False)


def _reconcile_overdue(makerspace_id, today, *, allow_enforce, unpaid=()):
    from apps.space_controls.models import SpaceControlState
    from apps.space_controls.services_access import lift_read_only, set_read_only
    from .hosting_type import is_hosted

    source = SpaceControlState.ReadOnlySource.PAYMENT_OVERDUE
    with transaction.atomic():
        space = lock_makerspace_rows((makerspace_id,), role="lock_only").first()
        if space is None:
            return None
        settings_row = PlatformHostingBillingSettings.load()
        overdue = HostingInvoice.objects.filter(makerspace=space, **overdue_q(today, settings_row.grace_days))
        if settings_row.auto_enforce_enabled and is_hosted(space) and overdue.exists():
            # Decision 2274: never while a payment page's result is unknown.
            if (allow_enforce and not overdue.exclude(provider_session_id="").exclude(provider_session_id__in=unpaid).exists()
                    and all(page[1] in unpaid for row in overdue for page in row.unclosed_pages)):
                return set_read_only(None, space.pk, OVERDUE_REASON, source=source)
        elif SpaceControlState.objects.filter(makerspace=space, read_only_at__isnull=False,
                                              read_only_source=source).exists():
            lift_read_only(None, space.pk, source=source)
    return None


def enforce_overdue(today=None, unpaid=None):
    """Read-only after the grace period, ONLY when the superadmin enabled auto-enforcement."""
    from apps.operations.sweep_isolation import keep_going
    from apps.space_controls.models import SpaceControlState
    from .availability import plans_enabled
    if not plans_enabled():
        return 0
    settings_row = PlatformHostingBillingSettings.current()
    today = today or timezone.localdate()
    space_ids = set(SpaceControlState.objects.filter(
        read_only_at__isnull=False, read_only_source=SpaceControlState.ReadOnlySource.PAYMENT_OVERDUE,
    ).values_list("makerspace_id", flat=True))
    if settings_row.auto_enforce_enabled:
        if unpaid is None:
            from .online_lookup import unpaid_pages
            unpaid = unpaid_pages()
        space_ids.update(HostingInvoice.objects.filter(
            makerspace__isnull=False, **overdue_q(today, settings_row.grace_days),
        ).values_list("makerspace_id", flat=True))
    changed = 0
    for space_id in sorted(space_ids):
        # SpaceControlConflict: archived or importing, so there is nothing to restrict.
        with keep_going("hosting.overdue_enforcement", makerspace_id=space_id), suppress(SpaceControlConflict):
            changed += bool(_reconcile_overdue(space_id, today, allow_enforce=True, unpaid=unpaid or ()))
    return changed
