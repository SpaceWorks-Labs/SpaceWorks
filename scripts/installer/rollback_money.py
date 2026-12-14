"""Replay provider outcomes from the sealed loss report with writers stopped."""

from decimal import Decimal

from django.db import transaction

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Payment, PaymentCaptureFlag, Refund, RefundCase
from apps.payments.money import to_minor_units
from apps.payments.online_settlement import settle_capture
from apps.payments.refund_policy import capture_for_refund, capture_payment_key, original_capture_id
from apps.payments.services_refund_cases import record_case, void_exhausted_cases
from apps.payments.services_refunds import settle_refund


PROVIDERS = {"stripe", "razorpay"}
PROVENANCE = ("provider", "stripe_provider", "stripe_connected_account_id", "stripe_application_fee_amount")
CHARGE_IDENTITY = ("makerspace_id", "member_id", "subject_type", "subject_id", "currency")
FLAG = PaymentCaptureFlag.Kind


def _payment(row, *, cancelled=False):
    fields = {field.attname for field in Payment._meta.concrete_fields}
    payment = Payment.objects.select_for_update().filter(pk=row["id"]).first()
    if payment is None:
        # Preserve the historical amount, ownership, provider, and frozen snapshots.
        # A missing subject/account or incompatible restored schema must keep the fence.
        values = {name: row[name] for name in (fields & row.keys()) - {
            "status", "method_label", "created_at", "updated_at", "checkout_url", "stripe_checkout_url",
        }}
        payment = Payment.objects.create(**values, status="canceled" if cancelled else "pending")
        audit.record(None, "payment.created", makerspace=payment.makerspace, target=payment,
                     meta={"rollback": True, "amount": str(payment.amount), "currency": payment.currency})
    if (any(getattr(payment, name) != row[name] for name in CHARGE_IDENTITY)
            or payment.amount != Decimal(row["amount"])):
        raise ValueError("Restored charge identity differs from captured charge")
    if payment.provider == "unclaimed" and payment.status == "pending":
        provenance = [field for field in PROVENANCE if field in fields and field in row]
        for field in provenance:
            setattr(payment, field, row[field])
        payment.save(update_fields=[*provenance, "updated_at"])
    if any(getattr(payment, field) != row[field] for field in PROVENANCE if field in row):
        raise ValueError("Restored charge provider differs from capture")
    return payment


def _flag(payment, row):
    from apps.payments.capture_flags import flag_after_terminal, record_flag

    provider, capture_id, kind = row["provider"], row["provider_payment_id"], row["kind"]
    if (provider != payment.provider or row["makerspace_id"] != payment.makerspace_id
            or not capture_id or kind not in {FLAG.LATE, FLAG.DUPLICATE, FLAG.MISMATCH}):
        raise ValueError("Unverifiable capture flag")
    matching = payment.capture_flags.filter(provider=provider, provider_payment_id=capture_id, kind=kind)
    if flag := matching.first():
        return flag
    facts = dict(provider=provider, provider_payment_id=capture_id, event_id=row["provider_event_id"],
                 minor=row["captured_minor"], currency=row["captured_currency"], prior_status=row["prior_status"])
    if kind == FLAG.LATE:
        if payment.status != "canceled":
            raise ValueError("Restored charge cannot accept the late capture")
        return flag_after_terminal(payment, **facts)
    return record_flag(payment, kind=kind, **facts)


def _capture(row, flags, *, backup):
    capture_id = row.get("stripe_payment_intent_id") if row["provider"] == "stripe" else row.get("external_payment_id")
    if not capture_id:
        raise ValueError("Provider capture is missing its reference")
    late = flags.get((FLAG.LATE, capture_id))
    payment = _payment(row, cancelled=late is not None)
    if late is not None:
        _flag(payment, late)
    elif payment.status == "paid_online":
        if original_capture_id(payment) != capture_id:
            raise ValueError("Restored charge has a different capture")
    elif payment.status == "pending":
        mismatch = flags.get((FLAG.MISMATCH, capture_id)) or row.get("rollback_capture_amount") or {}
        if flag := flags.get((FLAG.MISMATCH, capture_id)):
            _flag(payment, flag)
        settle_capture(payment, provider=row["provider"], capture_id=capture_id,
                       event_id=f"rollback:{backup}:{payment.pk}", polled=True,
                       minor=mismatch.get("captured_minor", to_minor_units(payment.amount, payment.currency)),
                       currency=mismatch.get("captured_currency", payment.currency),
                       method_label=row.get("method_label", ""))
    else:
        raise ValueError("Restored charge cannot accept the capture")
    return payment


def _bind_case(payment, refund, source):
    if source is None or source["status"] != "approved":
        return
    cases = RefundCase.objects.select_for_update().filter(payment=payment)
    if source["separate_capture"]:
        flag = capture_for_refund(payment, refund.capture_payment_key)
        if flag is None:
            raise ValueError("Restored capture is missing its approved refund case")
        case = cases.filter(pk=flag.refund_case_id).first()
    else:
        flag = None
        case = cases.filter(pk=source["id"]).first()
    if case is None:
        if flag is not None:
            raise ValueError("Restored capture is missing its refund case link")
        # The case can have been opened after the snapshot.
        case = RefundCase.objects.create(
            payment=payment, kind=source["kind"], area=source["area"], reason_code=source["reason_code"],
            due_amount=source["due_amount"], policy_snapshot=source["policy_snapshot"],
            requested_by_id=source["requested_by_id"], member_reason=source["member_reason"],
            status="approved",
        )
    if case.status == "approved" and case.refund_id == refund.pk:
        return
    if (case.separate_capture != source["separate_capture"] or case.reason_code != source["reason_code"]
            or case.status not in {"open", "approval_failed", "approved"}
            or (case.status == "approved" and case.refund_id is not None)):
        raise ValueError("Restored refund case identity differs")
    case.status, case.refund, case.approved_amount = "approved", refund, refund.amount
    case.decided_by_id, case.decided_at = source["decided_by_id"], source["decided_at"]
    case.decision_note = source["decision_note"]
    case.save(update_fields=["status", "refund", "approved_amount", "decided_by", "decided_at",
                             "decision_note", "updated_at"])
    record_case(None, "payment.refund_case_approved", case, refund_id=refund.pk, amount=str(refund.amount),
                rollback=True)


def _separate_capture(payment, key, case):
    if capture_for_refund(payment, key) is not None:
        return
    if case is None or not case["separate_capture"]:
        raise ValueError("Separate capture approval is missing")
    flag = next((flag for flag in payment.capture_flags.filter(
        kind__in=(FLAG.LATE, FLAG.DUPLICATE), provider=payment.provider, resolution="",
    ).exclude(provider_payment_id="") if capture_payment_key(flag.provider_payment_id) == key), None)
    if flag is None or flag.refund_case_id:
        raise ValueError("Restored capture does not match the refund")
    flag.refund_case = RefundCase.objects.create(
        payment=payment, kind=case["kind"], area=case["area"], reason_code=case["reason_code"],
        due_amount=case["due_amount"], policy_snapshot={**case["policy_snapshot"], "flag_id": flag.pk},
        separate_capture=True, status="open",
    )
    flag.save(update_fields=["refund_case"])
    record_case(None, "payment.refund_case_opened", flag.refund_case, rollback=True)


def _refund(row, case, *, backup, digest):
    from apps.payments.refund_policy import precision_ok
    from apps.payments.resolution import source_for_payment

    payment = Payment.objects.select_for_update().get(pk=row["payment_id"])
    external_id, status = row["external_refund_id"], row["status"]
    if status not in Refund.Status.values:
        raise ValueError("Invalid provider refund status")
    amount = Decimal(row["amount"])
    key = row.get("capture_payment_key", "")
    fields = {field.attname for field in Refund._meta.concrete_fields}
    identity = dict(payment=payment, provider=row["provider"], amount=amount, currency=row["currency"],
                    created_by_id=row["created_by_id"], reason=row["reason"])
    for name in ("capture_payment_key", "request_key_hash"):
        if name in fields:
            identity[name] = row.get(name, "")
        elif row.get(name):
            raise ValueError("Restored schema cannot preserve refund identity")
    if (payment.provider != row["provider"] or payment.currency != row["currency"]
            or not precision_ok(amount, payment.currency)
            or (not key and (payment.status != "paid_online" or not original_capture_id(payment)))):
        raise ValueError("Restored charge does not match the provider refund")
    if key:
        _separate_capture(payment, key, case)
    refund = Refund.objects.filter(pk=row["id"]).first()
    if refund is not None and any(getattr(refund, name) != value for name, value in identity.items()):
        raise ValueError("Restored refund has a different approval identity")

    if not external_id:
        if status == "failed":
            if refund is None:
                # A definitive refusal with no external movement still reserves its original PK below.
                return
        else:
            from apps.payments_rail.provider_poll import find_refund

            source = source_for_payment(payment)
            candidate = refund or Refund(id=row["id"], **identity)
            found = find_refund(candidate, source) if source is not None else None
            if found is None:
                raise ValueError("Provider outcome for an unbound refund is unresolved")
            external_id, provider_status = found
            if status == "succeeded" and provider_status != status:
                raise ValueError("Provider contradicts the sealed refund outcome")
            status = provider_status
    if refund is not None and (refund.external_refund_id or refund.status != "pending"):
        if (refund.external_refund_id, refund.status) == (external_id, status):
            _bind_case(payment, refund, case)
            return
        if refund.status != "pending" or refund.external_refund_id != external_id:
            raise ValueError("Restored refund has a different provider outcome")
    if refund is None:
        refund = Refund.objects.create(pk=row["id"], **identity)
    _bind_case(payment, refund, case)
    settled = settle_refund(refund, external_refund_id=external_id, status=status, actor=None)
    if (settled.external_refund_id, settled.status) != (external_id, status):
        raise ValueError("Provider refund did not reconcile to its sealed outcome")
    void_exhausted_cases(payment, actor=None)
    audit.record(None, "rollback.provider_refund_replayed", makerspace=payment.makerspace, target=payment,
                 meta={"backup": backup, "report_sha256": digest, "refund_id": refund.pk, "provider": refund.provider})


def _reserve_sequence(cursor, model, keys):
    if not keys:
        return
    cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [model._meta.db_table])
    (sequence,) = cursor.fetchone()
    cursor.execute("SELECT setval(%s::regclass, greatest(pg_sequence_last_value(%s::regclass), %s))",
                   [sequence, sequence, max(keys)])


@transaction.atomic
def replay(cursor, report, digest):
    backup = report["backup"]
    proof = {"backup": backup, "report_sha256": digest}
    action = "rollback.money_reconciliation_applied"
    if AuditLog.objects.filter(action=action, meta__contains=proof).exists():
        return
    tables = {}
    for item in report["reconciliation"]:
        row = item["row"]
        if item["status"] != "open" or (row is not None and row["id"] != item["id"]):
            raise ValueError("Invalid sealed reconciliation row")
        tables.setdefault(item["table"], {})[item["id"]] = row
    payments = tables.get("payments_payment", {})
    refunds = tables.get("payments_refund", {})
    cases = {row["refund_id"]: row for row in tables.get("payments_refundcase", {}).values()
             if row and row["refund_id"] and row["status"] == "approved"}
    flags = {}
    for row in tables.get("payments_paymentcaptureflag", {}).values():
        if row:
            flags.setdefault(row["payment_id"], {})[row["kind"], row["provider_payment_id"]] = row
    _reserve_sequence(cursor, Payment, payments)
    _reserve_sequence(cursor, Refund, refunds)
    _reserve_sequence(cursor, RefundCase, tables.get("payments_refundcase", {}))
    for row in payments.values():
        if row and row["status"] == "paid_online" and row["provider"] in PROVIDERS:
            _capture(row, flags.get(row["id"], {}), backup=backup)
    for payment_id, captures in flags.items():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        for row in captures.values():
            _flag(payment, row)
    # Apply provider failures first so an older reservation stopped by the provider
    # cannot prevent the subsequent valid refund from fitting the restored balance.
    online_refunds = [row for row in refunds.values() if row and row["provider"] in PROVIDERS]
    for row in sorted(online_refunds, key=lambda row: (row["status"] != "failed", row["id"])):
        _refund(row, cases.get(row["id"]), backup=backup, digest=digest)
    audit.record(None, action, meta=proof)
