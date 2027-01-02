"""Exact primary state/child assertions for each reimbursement HTTP operation."""
import json
from datetime import datetime
from decimal import Decimal

from apps.event_reimbursements.models import GrantAward, GrantRequest, ReimbursementClaim
from apps.event_reimbursements.budget_models import BudgetReservation, ReimbursementBudgetPool
from apps.event_reimbursements.config_models import ReimbursementProgramme
from apps.events.models import EventCommandReceipt
from apps.audit.models import AuditLog
from apps.payments.event_payouts.attachment_models import FinanceAttachment
from tests.payments.route_support_cx11b_g5 import ids

AUDITS = {
    "programme:POST": "programme_initialized", "programme:PATCH": "programme_configured",
    "request-decide": "request_decided", "crew-pool": "crew_pool_created",
    "direct-booking": "direct_booking_recorded", "direct-booking-cancel": "direct_booking_cancelled",
    "staff-claim": "staff_claim_filed", "claim-review": "claim_decided", "claim-extend": "claim_extended",
    "attendance-attest": "attendance_attested", "receipt-override": "receipt_override",
    "claim-correct-decision": "claim_decision_corrected",
    "member-event-reimbursement:POST": "request_draft_created",
    "member-event-reimbursement-request-submit": "requested",
    "member-event-reimbursement-request-withdraw": "request_withdrawn",
    "member-event-reimbursement-award-accept": "award_accepted",
    "member-event-reimbursement-award-decline": "forfeited",
    "member-event-reimbursement-claim:PUT": "claim_draft_saved",
    "member-event-reimbursement-claim-submit": "claim_submitted",
    "member-event-reimbursement-claim-appeal": "claim_appealed",
}


def assertions(op, objects, body, *, silenced=False):
    """`silenced`: the owning module is off, so the source enqueues no notice and audits no intent."""
    event = objects["reimbursement"]
    suffix = op.name.removeprefix("admin-event-reimbursement-")
    audit_key = f"{suffix}:{op.method}" if suffix in {
        "programme", "member-event-reimbursement", "member-event-reimbursement-claim"} else suffix
    action = AUDITS.get(audit_key)
    audit = ("event.reimbursement." + action,) if action and op.method != "GET" else ()
    if op.name.startswith("member-event-receipt-"):
        action = {"POST": "initiated", "DELETE": "discarded"}.get(op.method)
        if op.name.endswith("complete"):
            action = "upload_completed"
        audit = ("finance.attachment." + action,) if action else ()
    prefix = "finance.attachment." if op.name.startswith("member-event-receipt-") else "event.reimbursement."
    # Pin the complete cross-module audit delta, including permanent ledger and
    # attachment children. A namespace filter would hide a missing finance audit.
    full = {
        "admin-event-reimbursement-direct-booking": ("ledger.expense_recorded", *audit),
        "admin-event-reimbursement-direct-booking-cancel": ("ledger.entry_voided", *audit),
        "admin-event-reimbursement-claim-review": ("finance.attachment.bound",
            "finance.event_payout.settlement_projected", "finance.event_payout.decision_recorded",
            "event.reimbursement.claim_finalized", *audit),
        "admin-event-reimbursement-claim-correct-decision": ("finance.event_payout.settlement_projected",
            "finance.event_payout.decision_recorded", *audit),
        "member-event-reimbursement-claim-appeal": ("finance.event_payout.held", *audit),
    }
    audit, prefix = full.get(op.name, audit), None
    if op.name == "admin-event-reimbursement-programme" and op.method == "PATCH":
        audit = (*audit, "event.reimbursement.waitlist_preview_available")
    # 602/605: source-backed intents are audited even while every channel is off.
    # Keep the complete ordered audit delta, including these new receipts.
    inserts = {
        "event.reimbursement.requested": 3,
        "event.reimbursement.request_decided": 1,
        "event.reimbursement.award_accepted": 1,
        "event.reimbursement.forfeited": 1,
        "event.reimbursement.claim_extended": 1,
        "event.reimbursement.staff_claim_filed": 1,
        "event.reimbursement.claim_submitted": 1,
        "event.reimbursement.claim_appealed": 1,
        "event.reimbursement.claim_decided": 1,
        "event.reimbursement.claim_decision_corrected": 1,
        "event.reimbursement.waitlist_preview_available": 2,
        "finance.event_payout.decision_recorded": 1,
        "finance.event_payout.held": 1,
    }
    audit = tuple(value for action in audit
        for value in (action, *("notification.intent_created",) * (0 if silenced else inserts.get(action, 0))))
    before_intent = AuditLog.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
    versions = {key: row.version for key, row in objects.items() if hasattr(row, "version")}
    initial_assets = FinanceAttachment.objects.filter(event_id_snapshot=event.pk).count()

    def check(response):
        data = response.data
        programme = ReimbursementProgramme.objects.get(event=event)
        grant = GrantRequest.objects.filter(event=event).first()
        award = GrantAward.objects.filter(request__event=event).first()
        claim = ReimbursementClaim.objects.filter(event=event).first()
        owner_id = grant.member_id if grant else None
        manager_id = programme.approved_by_id
        notices = {
            "requested": (("reimbursement.requested", owner_id),
                ("reimbursement.queue", manager_id), ("reimbursement.queue", owner_id)),
            "request_decided": (("reimbursement.awarded", owner_id),),
            "award_accepted": (("reimbursement.award_accepted", owner_id),),
            "forfeited": (("reimbursement.forfeited", owner_id),),
            "claim_extended": (("reimbursement.claim_reminder", owner_id),),
            "staff_claim_filed": (("reimbursement.staff_claim_filed", owner_id),),
            "claim_submitted": (("reimbursement.claim_submitted", manager_id),),
            "claim_appealed": (("event_payout.held", owner_id), ("reimbursement.claim_appealed", manager_id)),
            "claim_decided": (("event_payout.approved", owner_id), ("reimbursement.decision", owner_id)),
            "claim_decision_corrected": (("event_payout.decision_corrected", owner_id),
                ("reimbursement.decision", owner_id)),
            "programme_configured": (("reimbursement.queue", manager_id), ("reimbursement.queue", owner_id)),
        }
        # Budget previews include the second local manager only if this world has one.
        if action == "programme_configured":
            from apps.makerspaces.models import MakerspaceMembership
            notices[action] = tuple(("reimbursement.queue", pk) for pk in
                MakerspaceMembership.staff_tracks.filter(makerspace=event.makerspace).order_by("user_id")
                .values_list("user_id", flat=True))
        expected_notices = () if op.method == "GET" or silenced else notices.get(action, ())
        assert list(AuditLog.objects.filter(pk__gt=before_intent, action="notification.intent_created")
            .order_by("pk").values_list("meta__event", "meta__recipient_id")) == list(expected_notices)
        if op.method == "GET":
            if suffix == "programme":
                assert (data["id"], data["enabled"], data["currency"]) == (programme.pk, True, "INR")
                assert [(r["id"], r["total_minor"]) for r in data["pools"]] == [(objects["pool"].pk, 1000000)]
            elif suffix == "request-list":
                assert ids(response) == [grant.pk]
                assert data["results"][0]["estimated_total_minor"] == 10000
            elif suffix == "staff-claim":  # what the form needs, and no amount (decision 2296)
                assert data == {"initialized": True, "currency": "INR", "allowed_categories": programme.allowed_categories}
            elif suffix == "claim-list":
                assert ids(response) == [claim.pk]
                assert data["results"][0]["current_revision"] == claim.current_revision_id
            elif suffix in {"claim-detail", "member-event-reimbursement-claim"}:
                assert (data["id"], data["state"], data["member_id"]) == (claim.pk, "submitted", claim.member_id)
                assert data["revisions"][0]["total_minor"] == 10000
                assert data["revisions"][0]["lines"][0]["receipt"]["asset_id"] == objects["asset"].pk
            elif op.name == "member-event-reimbursement":
                assert data["programme"]["id"] == programme.pk and data["available"] is True
                assert data["request"]["id"] == grant.pk and data["claim"]["id"] == claim.pk
            else:
                asset = FinanceAttachment.objects.get(pk=objects["asset"].pk)
                assert (data["asset_id"], data["sha256"], data["state"]) == (asset.pk, "a" * 64, "attached")
            return
        receipt = EventCommandReceipt.objects.get(event=event, operation_uuid=body["operation_id"])
        assert receipt.response_reference["id"] == data.get("id", data.get("asset_id"))
        if suffix == "programme":
            pool = ReimbursementBudgetPool.objects.get(pk=data["pool_id"])
            assert programme.pk == data["id"]
            if op.method == "POST":
                assert data["created"] is True and programme.enabled is False
                assert (pool.total_minor, pool.version) == (1000000, 1)
            else:
                assert (programme.award_accept_days, programme.version) == (9, versions["programme"] + 1)
                assert pool.total_minor == 1001000
        elif suffix == "crew-pool":
            pool = ReimbursementBudgetPool.objects.get(pk=data["pool_id"])
            assert (pool.audience, pool.total_minor, pool.version) == ("crew", 50000, 1)
            assert programme.pools.count() == 2
        elif suffix in {"request-decide", "direct-booking", "direct-booking-cancel"}:
            assert award.pk == data["award_id"]
            reservation = BudgetReservation.objects.get(award=award)
            if suffix == "request-decide":
                assert (grant.state, award.state, award.amount_minor) == ("awarded", "offered", 10000)
                assert (reservation.held_minor, reservation.committed_minor) == (10000, 0)
            elif suffix == "direct-booking":
                from apps.payments.models_ledger_entries import LedgerEntry
                entry = LedgerEntry.objects.get(pk=data["ledger_entry_id"])
                assert (entry.amount, entry.currency, entry.source_id) == (Decimal("80"), "inr", str(award.uuid))
                assert (award.state, reservation.committed_minor) == ("closed", 8000)
            else:
                from apps.payments.models_ledger_entries import LedgerEntry
                entry = LedgerEntry.objects.get(source_id=str(award.uuid))
                assert entry.voided_at is not None
                assert (grant.state, award.state, reservation.state) == ("declined", "forfeited", "released")
        elif suffix == "staff-claim":
            assert (grant.pk, grant.kind, grant.state, grant.estimated_total_minor) == (data["id"], "staff", "requested", 10000)
        elif op.name == "member-event-reimbursement" or op.name.endswith(("reimbursement-request-submit", "request-withdraw")):
            expected = "draft" if op.name == "member-event-reimbursement" else (
                "requested" if op.name.endswith("submit") else "withdrawn")
            assert (grant.pk, grant.state) == (data["id"], expected)
            if expected == "requested":
                assert grant.estimated_total_minor == 10000 and grant.need_statement == "Private support statement"
        elif "award-" in op.name:
            expected = "accepted" if op.name.endswith("accept") else "forfeited"
            assert (award.pk, award.state, award.version) == (data["id"], expected, versions["award"] + 1)
        elif suffix in {"claim-review", "claim-correct-decision"}:
            decision = claim.decisions.get(pk=data["decision_id"])
            expected = 10000 if suffix == "claim-review" else 5000
            assert (decision.approved_total_minor, decision.outcome) == (expected, body["outcome"])
            assert list(decision.line_decisions.values_list("approved_minor", flat=True)) == [expected]
            assert claim.current_decision_id == decision.pk and claim.state == body["outcome"]
            from apps.payments.event_payouts.obligation_models import EventPayoutObligation
            assert EventPayoutObligation.objects.get(source_uuid=claim.uuid).approved_minor == expected
        elif suffix == "claim-extend":
            assert claim.info_due_at == datetime.fromisoformat(body["due_at"])
            assert claim.due_revision == body["due_revision"] + 1
        elif suffix == "attendance-attest":
            from apps.event_reimbursements.claim_decision_models import ClaimAttendanceAttestation
            row = ClaimAttendanceAttestation.objects.get(pk=data["attestation_id"])
            assert (row.claim_id, row.registration_id, row.venue_evidence_refs) == (
                claim.pk, body["registration_id"], ["staff:venue-desk"])
        elif suffix == "receipt-override":
            from apps.payments.event_payouts.receipt_models import ReceiptAllocationOverride
            row = ReceiptAllocationOverride.objects.get(pk=data["override_id"])
            assert row.total_minor == 10000 and row.use_version == body["expected_receipt_use_version"] + 1
            assert row.allocation_snapshot["allocations"] == body["allocations"]
        elif op.name.endswith("claim-appeal"):
            assert (claim.state, claim.appeal_used) == ("under_review", True)
            assert claim.appeal.pk == data["appeal_id"] and claim.appeal.statement == "Additional evidence"
        elif op.name.endswith("claim-submit"):
            assert claim.state == "submitted" and claim.current_revision_id == data["claim_revision_id"]
            assert claim.current_revision.total_minor == 10000
            assert claim.current_revision.lines.get().finance_asset_id == objects["asset"].pk
        elif op.name == "member-event-reimbursement-claim":
            assert json.loads(claim.draft_payload)["lines"] == body["lines"]
            assert claim.version == versions["claim"] + 1
        else:
            asset = FinanceAttachment.objects.get(pk=data["asset_id"])
            assert (asset.owner_member_id, asset.binding_uuid) == (claim.member_id, claim.uuid)
            if op.name.endswith("create"):
                assert (asset.state, asset.expected_bytes, asset.original_filename) == ("initiated", 10, "receipt.pdf")
                assert FinanceAttachment.objects.filter(event_id_snapshot=event.pk).count() == initial_assets + 1
                assert data["upload"]["url"] == "https://storage.example.test/stage"
            elif op.name.endswith("complete"):
                assert (asset.state, asset.version) == ("uploaded", versions["asset"] + 1)
            else:
                assert (asset.state, asset.version) == ("expired", versions["asset"] + 1)
                assert asset.expired_at is not None
    return check, audit, prefix
