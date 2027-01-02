"""Request bodies for family B: every state-dependent token read from the database at call time.

The generic sampler cannot know a pool/payee/asset version, a live payee revision, a hold id or the cap an award may
carry, so these are the writers' own preconditions (cited per route), never a value learned from a refusal.
Returned facts are filtered to the route serializer's declared fields by the caller.
"""
from datetime import timedelta


def _now():
    from django.utils import timezone
    return timezone.now()


def obligation(world):
    row = world.objects["payments.EventPayoutObligation"]
    row.refresh_from_db()
    return row


_obligation = obligation


def _payee(row):
    from tests.census.adapters.d02b_chain import current_payee
    return current_payee(row)


def _programme(world):
    row = world.objects["programme"]
    row.refresh_from_db()
    pool = world.objects["pool"]
    pool.refresh_from_db()
    return row, pool


def programme_post(world):
    # create_or_get: the same (currency, total, settings) digest answers `created: false` (programme_workflow.py).
    return {"expected_version": 0, "currency": "INR", "initial_total_minor": 1000000, "initial_settings": {}}


def programme_patch(world):
    programme, pool = _programme(world)
    return {"expected_version": programme.version, "policy_revision": programme.finance_policy_revision,
            "settings": {"enabled": True}, "pool_id": pool.pk, "expected_pool_version": pool.version,
            "budget_delta_minor": 0, "reason_code": "approved", "reconciliation_confirmed": False}


def request_decide(world):
    row, (_, pool) = world.objects["request"], _programme(world)
    row.refresh_from_db()
    return {"expected_version": row.version, "expected_award_version": None, "expected_pool_version": pool.version,
            "outcome": "award", "amount_minor": 10000, "currency": "INR", "reason_code": "need_based"}


def direct_booking(world):
    row, (_, pool) = world.objects["request"], _programme(world)
    row.refresh_from_db()
    return {"expected_version": row.version, "expected_pool_version": pool.version, "amount_minor": 5000,
            "currency": "INR", "vendor": "D02 Air", "booked_on": _now().date().isoformat(), "method": "cash",
            "reference": "D02-BOOKED"}


def direct_booking_cancel(world):
    row, (_, pool) = world.objects["request"], _programme(world)
    row.refresh_from_db()
    return {"expected_version": row.version, "expected_pool_version": pool.version, "reason": "D02 booked in error"}


def staff_claim(world):
    return {"expected_version": 0, "category": "rail", "amount_minor": 5000, "currency": "INR", "note": "D02 staff claim"}


def claim_extend(world):
    claim = world.objects["claim"]
    claim.refresh_from_db()
    return {"expected_version": claim.version, "due_revision": claim.due_revision, "reason_code": "deadline_extension",
            "due_at": (max(claim.effective_due_at, _now()) + timedelta(days=1)).isoformat(), "note": "D02 extension"}


def claim_attest(world):
    from apps.event_reimbursements.attendance import current_registration
    claim, event = world.objects["claim"], world.objects["event"]
    claim.refresh_from_db()
    registration = current_registration(world.objects["grant_request"])
    registration.refresh_from_db()
    return {"expected_version": claim.version, "registration_id": registration.pk,
            "expected_attendance_revision": registration.attendance_revision,
            "attended_at": (event.starts_at + timedelta(hours=1)).isoformat(), "venue_evidence_refs": ["qr:d02-scan"],
            "reason_code": "attendance_exception", "note": "D02 attendance attestation"}


def receipt_override(world):
    import json
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    from apps.payments.event_payouts.receipt_models import ReceiptUse
    claim = world.objects["claim"]
    claim.refresh_from_db()
    line = json.loads(claim.draft_payload)["lines"][0]
    asset = FinanceAttachment.objects.get(binding_kind="claim", binding_uuid=claim.uuid)
    use = ReceiptUse.objects.filter(makerspace=world.space, sha256=asset.sha256).first()
    return {"expected_version": claim.version, "asset_id": asset.pk, "expected_receipt_use_version": use.version if use else 1,
            "receipt_total_minor": line["original_amount_minor"], "original_currency": line["original_currency"],
            "allocations": [{"claim_uuid": str(claim.uuid), "line_uuid": str(line["line_uuid"]),
                             "original_amount_minor": line["original_amount_minor"]}],
            "reason_code": "receipt_shared", "note": "D02 receipt allocation"}


def correct_decision(world):
    from apps.event_reimbursements.attendance import current_registration
    claim, (_, pool) = world.objects["claim"], _programme(world)
    claim.refresh_from_db()
    obligation = _obligation(world)
    registration = current_registration(world.objects["grant_request"])
    registration.refresh_from_db()
    line = claim.current_revision.lines.get()
    return {"expected_version": claim.version, "expected_pool_version": pool.version,
            "claim_revision_id": claim.current_revision_id, "expected_decision_sequence": claim.decisions.count(),
            "expected_obligation_version": obligation.version, "outcome": "approved",
            "line_decisions": [{"line_uuid": str(line.line_uuid), "approved_minor": line.converted_minor,
                                "reason_code": "approved"}],
            "eligibility_revision": registration.attendance_revision, "reason_code": "decision_correction",
            "note": "D02 correction"}


def payout_record(world):
    row = _obligation(world)
    payee = _payee(row)
    return {"expected_version": row.version, "amount_minor": 100, "currency": row.currency, "method": payee.method,
            "reference": "D02-PAID-2", "paid_at": (_now() - timedelta(minutes=1)).isoformat(),
            "payee_revision": str(payee.pk), "expected_payee_version": payee.version,
            "eligibility_revision": row.eligibility_revision}


def payout_amend(world):
    row = _obligation(world)
    entry = world.objects["payments.EventPayoutEntry"]
    entry.refresh_from_db()
    return {"expected_version": row.version, "amount_minor": 50, "currency": row.currency, "method": entry.method,
            "reference": "D02-AMENDED", "paid_at": (_now() - timedelta(minutes=1)).isoformat(),
            "payee_revision": str(entry.payee_revision_id), "eligibility_revision": row.eligibility_revision,
            "reason_code": "recording_error", "is_void": False}


def payout_cancel(world):
    row = _obligation(world)
    _, pool = _programme(world)
    return {"expected_version": row.version, "expected_revision_sequence": row.current_revision.sequence,
            "expected_pool_version": pool.version, "reason_code": "cancelled_by_finance", "note": "D02 cancellation"}


def payee_review(world, *, correction):
    row = _obligation(world)
    payee = _payee(row)
    facts = {"expected_version": row.version, "payee_revision_id": str(payee.pk), "expected_payee_version": payee.version,
             "reason_code": "owner_correction" if correction else "routing_verified"}
    if correction:
        facts["note"] = "Please confirm the routing details."
    return facts


def payee_reveal(world):
    row = _obligation(world)
    return {"expected_version": row.version, "expected_payee_version": _payee(row).version,
            "purpose": "verify_routing", "reason_code": "routing_verification"}


def payout_hold(world):
    row = _obligation(world)
    return {"expected_version": row.version, "eligibility_revision": row.eligibility_revision, "kind": "eligibility",
            "reason_code": "attendance_review", "note": "D02 review", "evidence_refs": [],
            "hold_until": (_now() + timedelta(days=7)).isoformat()}


def payout_release_hold(world):
    row = _obligation(world)
    hold = row.hold_history.filter(action="hold").order_by("-pk").first()
    return {**payout_hold(world), "hold_id": str(hold.pk), "reason_code": "attendance_confirmed"}


def payout_acknowledge(world):
    row = _obligation(world)
    return {"expected_version": row.version, "eligibility_revision": row.eligibility_revision,
            "reason_code": "verified_attendance"}


def payout_export(world):
    return {"expected_version": 0, "obligation_ids": [str(_obligation(world).pk)]}


def payee_put(world):
    row = _obligation(world)
    payee = _payee(row)
    return {"expected_version": row.version, "expected_payee_version": payee.version if payee else None,
            "country": "IN", "method": "cash", "template_key": "cash", "template_version": 1,
            "details": {"holder_name": "D02 payee"}, "disclosure_version": 1}


def payee_file_create(world):
    row = _obligation(world)
    payee = _payee(row)
    return {"expected_version": row.version, "payee_revision_id": str(payee.pk), "expected_payee_version": payee.version,
            "question_id": "routing_document", "filename": "routing.pdf", "bytes": 1024, "mime": "application/pdf"}


def payee_file_command(world):
    row = _obligation(world)
    asset = world.objects["payments.FinanceAttachment"]
    asset.refresh_from_db()
    return {"expected_version": row.version, "expected_asset_version": asset.version, "generation": asset.generation}
