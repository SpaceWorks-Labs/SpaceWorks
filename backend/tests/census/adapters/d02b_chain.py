"""D02 family B state: request -> award -> claim -> decision -> obligation -> payee -> payout, by the real writers.

Reuses d07_grant_rows (request/award/claim) and continues the same way tests/event_reimbursements/helpers.py
``submitted`` and tests/payments/event_payouts/test_ledger.py ``ready_payee`` do. Time is advanced only while a
real writer runs (``at``), exactly as those tests do with monkeypatch; every HTTP call later runs on the real clock.
Every step is idempotent (D02 dispatch and D07 prepare_family both reach the builders for one test) and keeps ids
in ``world.objects`` only for rows a URL selector addresses (never a second User: local_row(User) would go ambiguous).
"""
import hashlib
import json
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

AMOUNT = 10000
TEMPLATES = {"cash": ("cash", {"holder_name": "D02 payee"}),
             "bank_transfer": ("in_bank", {"holder_name": "D02 payee", "account_number": "123456789012",
                                           "ifsc": "HDFC0001234", "bank_name": "D02 Bank"})}


@contextmanager
def at(moment):
    from django.utils import timezone
    with patch.object(timezone, "now", lambda: moment):
        yield


def cmd(version=0, **values):
    return {"operation_id": uuid4(), "expected_version": version, **values}


def session(user, data=None, *, surface=None, reauth=False):
    """A real session-bound request; core payout commands bind the Idempotency-Key header to the body."""
    from apps.accounts import reauthentication
    from tests.accounts.test_reauthentication import request as session_request
    result = session_request(user, surface=surface) if surface else session_request(user)
    if data is not None:
        result.META["HTTP_IDEMPOTENCY_KEY"] = str(data["operation_id"])
        result.__dict__.pop("headers", None)
    if reauth:
        reauthentication.stamp(result)
    return result


def boundary(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def is_member(operation):
    return str(getattr(operation, "name", "")).rsplit(":", 1)[-1].startswith("member-")


def chain(world, member=False):
    """The grant chain (request, accepted award, draft claim) from d07_grant_rows."""
    from tests.census.adapters.d07_grant_rows import grant_rows
    from tests.census.adapters.d07_reimbursement_rows import reimbursement_rows
    return grant_rows(world, reimbursement_rows(world), as_member=member)


def reviewer(world, member):
    """Admin routes act as the world actor; member routes need a separate finance staff member."""
    if not member:
        return world.actor
    from apps.accounts.models import User
    user = User.objects.filter(username="d02b-finance").first()
    if user is None:
        from tests.accounts.account_factories import make_staff
        user = make_staff(world.space, username="d02b-finance")
    return user


def payout_policy(world):
    """Operator policy for this host only (a UserSettingsHolder attribute, dropped when the fixture's override ends)."""
    from django.conf import settings
    held = dict(getattr(settings, "EVENT_PAYOUT_TENANT_POLICIES", {}))
    held[str(world.space.pk)] = {"templates": [["IN", "cash", "cash", 1], ["IN", "bank_transfer", "in_bank", 1]],
                                 "routing_documents": [["IN", "bank_transfer"]]}
    settings.EVENT_PAYOUT_TENANT_POLICIES = held


def _confirm_application(registration):
    """An enabled hackathon event admits attendance only for a confirmed application (require_attendance_mapping)."""
    from django.utils import timezone
    from apps.events.hackathons.admission_models import HackathonApplication, HackathonConfig
    config = HackathonConfig.objects.filter(event_id=registration.event_id, enabled=True).first()
    if config is None or HackathonApplication.objects.filter(registration=registration).exists():
        return
    now = timezone.now()
    HackathonApplication.objects.create(
        event=registration.event, member=registration.member, registration=registration, state="confirmed",
        submitted_at=now, coc_revision=config.coc_revision, coc_accepted_at=now,
        answer_event_date_revision=registration.event.event_date_revision)


def attended(world, member=False):
    """The claim owner's registration marked attended through the sole attendance writer (a venue QR scan)."""
    from apps.event_reimbursements.attendance import current_registration
    from apps.events.services_checkin import mark_attended_with_event
    objs = chain(world, member)
    event, registration = objs["event"], current_registration(objs["grant_request"])
    registration.refresh_from_db()
    if registration.status == "attended":
        return registration
    # Physical venue evidence (attendance.evidence) needs an indoor/outdoor event, as the reimbursement tests build.
    event.location_kind = "indoor"
    event.save(update_fields=["location_kind"])
    _confirm_application(registration)
    with boundary(world), at(event.starts_at + timedelta(hours=1)):
        mark_attended_with_event(registration, actor=reviewer(world, member), source="qr")
    registration.refresh_from_db()
    return registration


def receipt(world, claim, amount=AMOUNT, *, payload=None, final_version_id=""):
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    held = FinanceAttachment.objects.filter(binding_kind="claim", binding_uuid=claim.uuid).first()
    if held is not None:
        return held
    identity = uuid4().hex
    event = claim.event
    # 1290 sweep: let a byte-serving control retain the actual size and digest of its fixture; backend/apps/payments/event_payouts/downloads.py:30-34,57-64
    length = 10 if payload is None else len(payload)
    digest = hashlib.sha256(claim.uuid.bytes if payload is None else payload).hexdigest()
    with boundary(world):
        row = FinanceAttachment.objects.create(makerspace=world.space, event=event, event_id_snapshot=event.pk,
            event_title_snapshot=event.title, owner_member=claim.member, purpose="reimbursement_receipt",
            binding_kind="claim", binding_uuid=claim.uuid, question_id="receipt", state="ready", expected_bytes=length,
            actual_bytes=length, declared_mime="application/pdf", canonical_mime="application/pdf", sha256=digest,
            original_filename="d02-receipt.pdf", staging_key="finance/staging/" + identity,
            object_key="finance/final/" + identity, scan_status="clean", scanner_policy="test",
            retention_policy_revision=1, retention_days_snapshot=2555, final_version_id=final_version_id)
        # attach_locked allows a ready upload only inside 24h of created_at; claim_workflow runs at event.ends_at + 1 day.
        FinanceAttachment.objects.filter(pk=row.pk).update(created_at=event.ends_at + timedelta(hours=12))
        row.refresh_from_db()
        return row


def line_for(event, asset, amount=AMOUNT):
    return {"line_uuid": uuid4(), "category": "rail", "vendor": "D02 vendor", "description": "Travel",
        "traveller": "D02 traveller", "expense_date": event.starts_at.date(), "original_amount_minor": amount,
        "original_currency": "INR", "fx_rate": "1.000000000000", "rate_date": event.starts_at.date(),
        "rate_source": "receipt", "source_note": "", "route": {"origin": "Kochi", "destination": "Bengaluru", "mode": "rail"},
        "receipt": {"asset_id": asset.pk, "generation": 1, "sha256": asset.sha256, "receipt_total_minor": amount}}


def drafted(world, member=False):
    """The owner saved a one-line draft claim with a ready receipt (the override route's precondition)."""
    from apps.event_reimbursements import claim_workflow
    objs = chain(world, member)
    claim, event = objs["claim"], objs["event"]
    claim.refresh_from_db()
    if claim.draft_payload != "{}":
        return claim
    asset = receipt(world, claim)
    with boundary(world), at(event.ends_at + timedelta(days=1)):
        claim_workflow.save_draft(event_id=event.pk, actor=claim.member, request=session(claim.member, surface="member"),
            data=cmd(claim.version, lines=[line_for(event, asset)]))
    claim.refresh_from_db()
    world.objects.update({"event_reimbursements.ReimbursementClaim": claim, "claim": claim})
    return claim


def decided(world, member=False):
    """Submitted claim approved by finance; core creates the permanent payout obligation."""
    from apps.event_reimbursements import claim_workflow
    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    held = world.objects.get("payments.EventPayoutObligation")
    if held is not None:
        held.refresh_from_db()
        return held
    objs = chain(world, member)
    claim, event, pool = objs["claim"], objs["event"], objs["pool"]
    registration = attended(world, member)
    drafted(world, member)
    claim.refresh_from_db()
    line = json.loads(claim.draft_payload)["lines"][0]
    with boundary(world), at(event.ends_at + timedelta(days=1)):
        claim_workflow.submit(event_id=event.pk, actor=claim.member, request=session(claim.member, surface="member"),
            data=cmd(claim.version, current_revision=None))
        claim.refresh_from_db()
        pool.refresh_from_db()
        claim_workflow.decide(request=session(reviewer(world, member), reauth=True), event_id=event.pk, claim_id=claim.pk,
            data=cmd(claim.version, mode="decide", expected_pool_version=pool.version,
                expected_decision_sequence=claim.decisions.count(), expected_obligation_version=None,
                claim_revision_id=claim.current_revision_id, outcome="approved", line_decisions=[{
                    "line_uuid": line["line_uuid"], "approved_minor": AMOUNT, "reason_code": "approved"}],
                eligibility_revision=registration.attendance_revision, reason_code="approved", note="D02 approved"))
    claim.refresh_from_db()
    row = EventPayoutObligation.objects.get(source_uuid=claim.uuid)
    world.objects.update({"event_reimbursements.ReimbursementClaim": claim, "claim": claim,
                          "payments.EventPayoutObligation": row, "obligation": row})
    return row


def acknowledged(world, member=False):
    from apps.payments.event_payouts import eligibility_workflow
    row = decided(world, member)
    if row.eligibility_status != "eligible":
        data = cmd(row.version, eligibility_revision=row.eligibility_revision, reason_code="verified_attendance")
        with boundary(world):
            eligibility_workflow.acknowledge(request=session(reviewer(world, member), data, reauth=True),
                                             obligation_id=row.pk, data=data)
        row.refresh_from_db()
    return row


def current_payee(row):
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    return EventPayeeRevision.objects.filter(obligation=row, state="current").first()


def payee(world, member=False, method="cash"):
    """The owner's routing details, submitted through the real writer under this host's operator policy."""
    from apps.payments.event_payouts import payee_workflow
    row = decided(world, member)
    held = current_payee(row)
    if held is not None:
        return held
    payout_policy(world)
    key, details = TEMPLATES[method]
    data = cmd(row.version, expected_payee_version=None, country="IN", template_key=key, template_version=1,
               method=method, details=details, disclosure_version=1)
    with boundary(world):
        payee_workflow.put(request=session(row.owner_member, data, surface="member"), obligation_id=row.pk, data=data)
    row.refresh_from_db()
    return current_payee(row)


def verified(world, member=False):
    """Eligible obligation with a verified routing payee: what record and export need."""
    from apps.payments.event_payouts import payee_workflow
    payee(world, member)
    row = acknowledged(world, member)
    row_payee = current_payee(row)
    if not row_payee.verified_at:
        data = cmd(row.version, payee_revision_id=row_payee.pk, expected_payee_version=row_payee.version,
                   reason_code="routing_verified")
        with boundary(world):
            payee_workflow.review(request=session(reviewer(world, member), data, reauth=True),
                                  obligation_id=row.pk, data=data, verified=True)
        row.refresh_from_db()
    return row


def recorded(world, member=False):
    """A partial payout entry (the amend route addresses an entry)."""
    from django.utils import timezone
    from apps.payments.event_payouts import payout_workflow
    row = verified(world, member)
    held = world.objects.get("payments.EventPayoutEntry")
    if held is not None:
        return held
    row_payee = current_payee(row)
    data = cmd(row.version, amount_minor=100, currency=row.currency, method=row_payee.method, reference="D02-PAID-1",
               paid_at=timezone.now(), payee_revision=row_payee.pk, expected_payee_version=row_payee.version,
               eligibility_revision=row.eligibility_revision)
    with boundary(world):
        payout_workflow.record(request=session(reviewer(world, member), data, reauth=True), obligation_id=row.pk, data=data)
    entry = row.entries.get()
    world.objects.update({"payments.EventPayoutEntry": entry, "entry": entry})
    return entry


def held(world, member=False):
    from django.utils import timezone
    from apps.payments.event_payouts import eligibility_workflow
    row = decided(world, member)
    if row.hold_history.filter(action="hold").exists():
        return row
    data = cmd(row.version, eligibility_revision=row.eligibility_revision, kind="eligibility",
               reason_code="attendance_review", note="D02 review", evidence_refs=[],
               hold_until=timezone.now() + timedelta(days=7))
    with boundary(world):
        eligibility_workflow.hold(request=session(reviewer(world, member), data, reauth=True), obligation_id=row.pk, data=data)
    row.refresh_from_db()
    return row


def payee_file(world, member=False):
    """An initiated routing-document upload on an unverified bank-transfer payee, from the owner's own create command."""
    from apps.payments.event_payouts import file_commands
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    row_payee = payee(world, member, "bank_transfer")
    row = decided(world, member)
    asset = FinanceAttachment.objects.filter(obligation=row, binding_kind="payee").first()
    if asset is None:
        data = cmd(row.version, payee_revision_id=row_payee.pk, expected_payee_version=row_payee.version,
                   question_id="routing_document", filename="routing.pdf", bytes=1024, mime="application/pdf")
        with boundary(world):
            file_commands.create(request=session(row.owner_member, data, surface="member"), obligation_id=row.pk, data=data)
        asset = FinanceAttachment.objects.get(obligation=row, binding_kind="payee")
    world.objects.update({"payments.FinanceAttachment": asset, "attachment": asset})
    return asset

