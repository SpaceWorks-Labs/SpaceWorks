"""D02 lane D state: the owner-side reimbursement scenario (claim, receipts, appeal) and the admin claim review.

Everything is built through the real writers, reusing lane B's d02b_chain (grant chain, attendance, receipts, claim
commands, session/boundary/at helpers). The one difference from lane B: these routes run on the REAL clock inside the
HTTP request (``claim_workflow`` and ``receipt_uploads.require_claim`` read ``event.ends_at <= now < due``), so
``ended`` first moves the fixture event into the past; every later writer still runs under ``at()`` as in lane B.
"""
import json
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

from tests.census.adapters import d02b_chain as chain
from tests.census.adapters.d02b_chain import AMOUNT, at, boundary, cmd, session

CHAIN_KEYS = frozenset({
    "event_reimbursements.GrantRequest", "grant_request", "request", "event_reimbursements.GrantAward", "award",
    "event_reimbursements.ReimbursementClaim", "claim", "payments.EventPayoutObligation", "obligation",
    "payments.EventPayoutEntry", "entry", "payments.FinanceAttachment", "attachment", "d02b_second"})


def plain(value):
    """What a JSON client would send (dates, UUIDs and decimals as strings)."""
    from django.core.serializers.json import DjangoJSONEncoder
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def ended(world):
    """The fixture event finished an hour ago (it starts in an hour and ends two hours later by default)."""
    from django.utils import timezone
    from apps.events.models import Event
    event = world.objects["event"]
    event.refresh_from_db()
    now = timezone.now()
    if event.ends_at <= now:
        return event
    shift = event.ends_at - now + timedelta(hours=1)
    Event.objects.filter(pk=event.pk).update(starts_at=event.starts_at - shift, ends_at=event.ends_at - shift)
    event.refresh_from_db()
    return event


def owner_claim(world, member=True):
    """Ended event + the grant chain; the claim is a draft with no lines. ``member`` makes the actor its owner."""
    # 1290 sweep: the award is decided while the event is still ahead (award_workflow.py:82 needs now < ends_at);
    # only then is the event moved into the past, so a fresh isolated world builds the same chain as D07
    chain.chain(world, member)
    ended(world)
    claim = world.objects["claim"]
    claim.refresh_from_db()
    return claim


def ready_receipt(world, member=True):
    return chain.receipt(world, owner_claim(world, member))


def line(world, member=True):
    """One valid claim line bound to the claim's ready receipt."""
    claim = owner_claim(world, member)
    return plain(chain.line_for(claim.event, chain.receipt(world, claim)))


def drafted(world, member=True):
    ended(world)
    claim = chain.drafted(world, member)
    claim.refresh_from_db()
    return claim


def submitted(world, member=True):
    """Attended owner, saved one-line draft, then the owner's own submit (the writer lane B's ``decided`` uses)."""
    from apps.event_reimbursements import claim_workflow
    ended(world)
    chain.attended(world, member)
    claim = drafted(world, member)
    if claim.current_revision_id is None:
        with boundary(world), at(claim.event.ends_at + timedelta(days=1)):
            claim_workflow.submit(event_id=claim.event_id, actor=claim.member,
                                  request=session(claim.member, surface="member"),
                                  data=cmd(claim.version, current_revision=None))
        claim.refresh_from_db()
    world.objects.update({"event_reimbursements.ReimbursementClaim": claim, "claim": claim})
    return claim


def rejected(world, member=True):
    """Finance rejected the submitted claim: inside the 7-day appeal window the owner may appeal once."""
    from apps.event_reimbursements import claim_workflow
    claim = submitted(world, member)
    if claim.state in ("rejected", "partially_approved"):
        return claim
    registration = chain.attended(world, member)
    pool = world.objects["pool"]
    pool.refresh_from_db()
    entry = json.loads(claim.draft_payload)["lines"][0]
    with boundary(world), at(claim.event.ends_at + timedelta(days=1)):
        claim_workflow.decide(request=session(chain.reviewer(world, member), reauth=True), event_id=claim.event_id,
            claim_id=claim.pk, data=cmd(claim.version, mode="decide", expected_pool_version=pool.version,
                expected_decision_sequence=claim.decisions.count(), expected_obligation_version=None,
                claim_revision_id=claim.current_revision_id, outcome="rejected", line_decisions=[{
                    "line_uuid": entry["line_uuid"], "approved_minor": 0, "reason_code": "ineligible"}],
                eligibility_revision=registration.attendance_revision, reason_code="ineligible", note="D02 rejected"))
    claim.refresh_from_db()
    return claim


def initiated_receipt(world, member=True):
    """The owner's receipt upload in the 'initiated' state, from the owner's own create command (real presign)."""
    from apps.payments.event_payouts.attachment_models import FinanceAttachment
    from apps.event_reimbursements import receipt_commands
    claim = owner_claim(world, member)
    asset = FinanceAttachment.objects.filter(binding_kind="claim", binding_uuid=claim.uuid, state="initiated").first()
    if asset is None:
        data = cmd(claim.version, claim_uuid=claim.uuid, question_id="receipt", filename="d02-receipt.pdf",
                   bytes=1024, mime="application/pdf")
        with boundary(world):
            receipt_commands.create_claim_upload(request=session(claim.member, data, surface="member"),
                                                 event_id=claim.event_id, claim_uuid=claim.uuid, data=data)
        asset = FinanceAttachment.objects.get(binding_kind="claim", binding_uuid=claim.uuid, state="initiated")
    world.objects.update({"payments.FinanceAttachment": asset, "attachment": asset, "d02d_receipt": asset})
    return asset


def request_world(world):
    """A registered attendee with the programme enabled and NO request yet (what ``request/submit`` creates)."""
    from tests.census.adapters.d07_reimbursement_rows import reimbursement_rows
    return reimbursement_rows(world)


def other_obligation(world):
    """A second claimant's verified obligation, built in a copy of the world so lane B's single-row keys keep
    pointing at the first claimant. Only the shared programme/pool rows are common to both chains."""
    held = world.objects.get("d02d_other")
    if held is not None:
        held.refresh_from_db()
        return held
    from tests.census.adapters.d07_grant_rows import grant_rows
    from tests.census.adapters.d07_reimbursement_rows import reimbursement_rows
    scratch = replace(world, objects={key: row for key, row in world.objects.items() if key not in CHAIN_KEYS})
    grant_rows(scratch, reimbursement_rows(scratch), as_member=False, owner_name="d02d-second-owner")
    row = chain.verified(scratch)
    world.objects["d02d_other"] = row
    return row


def two_verified(world, member=False):
    """Two ready obligations: an export of both has a shorter valid selection to use as the changed intent."""
    first = chain.verified(world, member)
    other_obligation(world)
    return first


def request_block(world):
    """The request submission block for the current programme version, as plain JSON."""
    from tests.event_reimbursements.helpers import block
    programme = world.objects["programme"]
    programme.refresh_from_db()
    return plain(block(SimpleNamespace(programme=programme, event=world.objects["event"]), AMOUNT))
