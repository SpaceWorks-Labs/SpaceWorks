"""The finance ledger's write API, the ONE way money-out (and non-charge money-in) is recorded.

Stable contract for every lane that moves money (#94, LANE-RULES §12):

    record_expense(makerspace, domain, machine_type, amount, currency, method, reference,
                   receipt, source_kind, source_id, actor, *, category="other_expense",
                   description="", entry_date=None, counterparty="", event=None) -> LedgerEntry
    record_receipt(...same shape..., category="other_income") -> LedgerEntry
    void(entry, actor, reason) -> LedgerEntry

* Always recorded (#128 C-15): `finance.ledger` hides only the screens and reports, so
  these functions never consult it. Money never moves here; they record that it moved.
* `domain` is one of `LedgerEntry.Domain` (inventory, loans, machines, bookings, events,
  membership, donations, shop, general); `machine_type` (a MachineType or id, or None) is
  only allowed with domain `machines`. Together they decide who sees the row (#100).
* `method` is one of `LedgerEntry.Method`; cash lands in the cash account, every other
  method in the bank account (the receipts-and-payments split per financial year).
* `receipt` is an optional `evidence.EvidencePhoto` of this space (a photo or PDF of the bill),
  uploaded through the staging-key presign; it is finalized and marked consumed here, in
  the same transaction, and can back exactly one entry.
* `source_kind`/`source_id` name what caused the row (`procurement.to_buy` + item id,
  `repairs.payout` + job id, ...). A second call for the same live source returns the
  first row when the amount and currency match and refuses (`ledger_source_conflict`)
  otherwise, so a retried caller never records spending twice. Use `source_kind="manual"`
  with no id only for rows staff type in.
* `idempotency_key` (money typed in by hand) books one entry per key, person and body; a repeat returns the
  first row marked `repeat_of` (`apps.audit.command_retry`).
* Callers authorize the actor in their own workflow first; `finance_scope.finance_view(
  actor, space).may_record(domain, machine_type_id)` is the shared answer.
* Every write emits `ledger.expense_recorded` / `ledger.entry_created` / `ledger.entry_voided`.
"""

from django.utils.translation import gettext
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.command_retry import booked_before, intent
from apps.core.lock_order import lock_audited_rows, lock_makerspaces
from apps.makerspaces.local_time import local_now
from apps.payments.exceptions_ledger import LedgerConflict
from apps.payments.models_ledger_entries import LedgerEntry


def _machine_type(machine_type):
    if machine_type is None or machine_type == "":
        return None
    from apps.machines.models import MachineType

    if isinstance(machine_type, MachineType):
        return machine_type
    found = MachineType.objects.filter(pk=machine_type).first()
    if found is None:
        raise LedgerConflict(gettext("That machine type does not exist."), "machine_type_invalid")
    return found


def _staged_receipt(makerspace, receipt):
    """(photo, finalized size) for an uploaded receipt, promoted OUTSIDE any row lock."""
    if receipt is None or receipt == "":
        return None, None
    from django.conf import settings

    from apps.tenant_migration.gate_runtime import assert_write_allowed

    from apps.evidence import storage
    from apps.evidence.models import EvidencePhoto

    photo = receipt if isinstance(receipt, EvidencePhoto) else EvidencePhoto.objects.filter(pk=receipt).first()
    if photo is None or photo.makerspace_id != makerspace.pk or photo.evidence_type != "receipt":
        raise LedgerConflict(gettext("That receipt upload is not in this space."), "receipt_invalid")
    assert_write_allowed(makerspace.pk)
    try:
        finalized = storage.finalize_upload(photo, settings.EVIDENCE_MAX_BYTES)
    except storage.EvidenceObjectValidationError:
        raise LedgerConflict(gettext("The receipt upload is invalid, expired or too large."), "receipt_invalid")
    if finalized is None:
        raise LedgerConflict(gettext("The receipt has not been uploaded yet."), "receipt_not_uploaded")
    if photo.content_type and getattr(finalized, "content_type", "") != photo.content_type:
        # The presign bound one MIME type; a different file behind it is refused (#155).
        raise LedgerConflict(gettext("The uploaded file is not the type that was announced."), "receipt_type_mismatch")
    return photo, getattr(finalized, "size", None)


def _attach_receipt(photo, size):
    """Inside the recording transaction: retention lock order, quota once, consumed mark."""
    if photo is None:
        return None
    from apps.evidence.consumption import mark_consumed
    from apps.evidence.finalization import charge_storage_once, lock_evidence_for_attachment

    if not lock_evidence_for_attachment(photo.pk):
        raise LedgerConflict(gettext("The receipt has expired under the retention policy."), "receipt_invalid")
    if LedgerEntry.objects.filter(receipt=photo).exists():
        raise LedgerConflict(gettext("That receipt is already attached to another entry."), "receipt_in_use")
    charge_storage_once(photo, size or photo.size_bytes or 0)
    mark_consumed(photo)
    return photo


def account_for(method):
    return LedgerEntry.Account.CASH if method == LedgerEntry.Method.CASH else LedgerEntry.Account.BANK


def _existing_source(rows, amount, currency):
    existing = rows.first()
    if existing is not None and (existing.amount, existing.currency) != (amount, currency):
        raise LedgerConflict(gettext("This source already has a different live ledger entry; void it first."),
                             "ledger_source_conflict")
    return existing


@transaction.atomic
def _record(kind, makerspace, domain, machine_type, amount, currency, method, reference, receipt, source_kind,
            source_id, actor, *, category, description, entry_date, counterparty, event, idempotency_key=""):
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    assert_write_allowed(makerspace.pk)
    attach_receipt = receipt[0] is not None
    lock_makerspaces((makerspace.pk,), role="write", serialize=attach_receipt or bool(idempotency_key))
    prior, retry = booked_before(LedgerEntry.objects, makerspace, actor=actor, key=idempotency_key, area="ledger", lookup={},
                                 actions=("ledger.expense_recorded", "ledger.entry_created"), payload=intent({
        "kind": kind, "domain": domain, "machine_type": machine_type, "amount": amount, "currency": currency,
        "method": method, "reference": reference, "receipt": receipt[0], "source_kind": source_kind,
        "source_id": source_id, "category": category, "description": description, "entry_date": entry_date,
        "counterparty": counterparty, "event": event}))
    if prior is not None:
        return prior
    source_id = str(source_id or "")
    currency = (currency or "").lower()
    amount = Decimal(amount)
    source_rows = LedgerEntry.objects.none()
    if source_id:
        source_rows = LedgerEntry.objects.select_for_update().filter(
            makerspace=makerspace, kind=kind, source_kind=source_kind, source_id=source_id, voided_at__isnull=True,
        )
    existing = _existing_source(source_rows, amount, currency)
    if existing is not None:
        return existing
    machine_type = _machine_type(machine_type)
    if machine_type is not None and domain != LedgerEntry.Domain.MACHINES:
        raise LedgerConflict(gettext("A machine type belongs on a machines entry."), "machine_type_invalid")
    from django.core.exceptions import ValidationError
    try:
        with transaction.atomic():
            entry = LedgerEntry.objects.create(
                makerspace=makerspace, kind=kind, domain=domain, machine_type=machine_type,
                machine_type_label=getattr(machine_type, "name", "")[:120] if machine_type else "",
                event=event, category=category, method=method, account=account_for(method), amount=amount,
                currency=currency, entry_date=entry_date or local_now(makerspace).date(),
                description=(description or "")[:300] or category.replace("_", " ").capitalize(),
                counterparty=(counterparty or "")[:150],
                reference=(reference or "")[:64], source_kind=source_kind, source_id=source_id,
                receipt=_attach_receipt(*receipt) if attach_receipt else None, created_by=actor)
    except (ValidationError, IntegrityError) as exc:
        # Model validation or the unique constraint can observe a concurrent insert.
        existing = _existing_source(source_rows, amount, currency)
        if existing is not None:
            return existing
        if isinstance(exc, ValidationError):
            raise LedgerConflict("; ".join(exc.messages), "ledger_entry_invalid") from exc
        raise LedgerConflict(gettext("This source already has a live ledger entry."), "ledger_source_conflict") from exc
    if kind == LedgerEntry.Kind.EXPENSE:
        audit.record(actor, "ledger.expense_recorded", makerspace=makerspace, target=entry, meta={
            "domain": domain, "machine_type_id": entry.machine_type_id, "category": category,
            "source_kind": source_kind, "source_id": source_id, "currency": currency, "account": entry.account,
            "retry_key": retry.get("retry_key"), "retry_digest": retry.get("retry_digest")})
    else:
        audit.record(actor, "ledger.entry_created", makerspace=makerspace, target=entry, meta={
            "domain": domain, "machine_type_id": entry.machine_type_id, "category": category,
            "source_kind": source_kind, "source_id": source_id, "currency": currency, "account": entry.account,
            "retry_key": retry.get("retry_key"), "retry_digest": retry.get("retry_digest")})
    return entry


def record_expense(makerspace, domain, machine_type, amount, currency, method, reference, receipt, source_kind,
                   source_id, actor, *, category="other_expense", description="", entry_date=None, counterparty="",
                   event=None, idempotency_key=""):
    """Record money the space paid out. See the module docstring for the contract."""
    return _record(LedgerEntry.Kind.EXPENSE, makerspace, domain, machine_type, amount, currency, method,
                   reference, _staged_receipt(makerspace, receipt), source_kind, source_id, actor,
                   category=category, description=description, entry_date=entry_date,
                   counterparty=counterparty, event=event, idempotency_key=idempotency_key)


def record_receipt(makerspace, domain, machine_type, amount, currency, method, reference, receipt, source_kind,
                   source_id, actor, *, category="other_income", description="", entry_date=None, counterparty="",
                   event=None, idempotency_key=""):
    """Record money the space received that is not a member charge (a donation, a grant)."""
    return _record(LedgerEntry.Kind.RECEIPT, makerspace, domain, machine_type, amount, currency, method,
                   reference, _staged_receipt(makerspace, receipt), source_kind, source_id, actor,
                   category=category, description=description, entry_date=entry_date,
                   counterparty=counterparty, event=event, idempotency_key=idempotency_key)


@transaction.atomic
def void(entry, actor, reason):
    """Void a live entry with a reason. The row stays; it drops out of every total."""
    entry = lock_audited_rows(LedgerEntry.objects.filter(pk=getattr(entry, "pk", entry)), role="write").get()
    if entry.voided_at is not None:
        raise LedgerConflict(gettext("This entry is already void."), "ledger_entry_voided")
    reason = (reason or "").strip()[:300]
    if not reason:
        raise LedgerConflict(gettext("Say why the entry is void."), "void_reason_required")
    entry.voided_at, entry.voided_by, entry.void_reason = timezone.now(), actor, reason
    entry.save(update_fields=["voided_at", "voided_by", "void_reason"])
    audit.record(actor, "ledger.entry_voided", makerspace=entry.makerspace, target=entry,
                 meta={"kind": entry.kind, "domain": entry.domain, "category": entry.category,
                       "source_kind": entry.source_kind})
    return entry
