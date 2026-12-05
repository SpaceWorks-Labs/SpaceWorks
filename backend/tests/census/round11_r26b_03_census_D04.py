"""Round 26B shard 03 (decisions 627, 760, 996): reimbursement CLAIM deadlines through the real journey (``round11_r26b_world_reimb_census_D04``).

Claim deadlines are absolute instants compared with the clock (never a tenant day); a persisted, attended, awarded claim whose due instant is the New York scenario
day's ``end`` is driven through the real commands with the clock at ``end - 1us`` / ``end`` / ``end + 1us``:

* ``claim_workflow.save_draft`` / ``submit``  allowed while ``now < effective_due_at`` (strict); at the due instant the typed refusal is ``claim_closed``
* ``claim_commands.extend``                   the new deadline must be ``> max(previous, now)``: a deadline equal to the probe instant is ``invalid_deadline`` (strict)
* ``claim_decisions.decide``                  a rejection stamps ``decided_at = now`` and ``appeal_due_at = decided_at + 7 ELAPSED days`` (not seven local days: the DST
                                              scenarios would differ by an hour)
* ``claim_workflow.appeal``                   allowed while ``now < appeal_due_at`` (strict)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, freeze
from tests.census.round11_r26b_world_census_D04 import DAY, HOUR, key
from tests.census.round11_r26b_world_reimb_census_D04 import fresh, refused, reimb_world

LIVE = (True, False, False)


def claim_line(world, asset, amount):
    day = world.event.starts_at.date()
    return {"line_uuid": uuid4(), "category": "rail", "vendor": "Private vendor", "description": "Travel", "traveller": "Private traveller",
            "expense_date": day, "original_amount_minor": amount, "original_currency": "INR", "fx_rate": "1.000000000000",
            "rate_date": day, "rate_source": "receipt", "source_note": "",
            "route": {"origin": "Kochi", "destination": "Bengaluru", "mode": "rail"},
            "receipt": {"asset_id": asset.pk, "generation": 1, "sha256": asset.sha256, "receipt_total_minor": amount}}


def claim_world(patch, end, *, due, drafted=False, submitted=False):
    """An attended, accepted award and an open claim due at ``due``; the clock is left at ``end - 1h`` (after the event). Returns ``(world, claim, line)``."""
    from apps.event_reimbursements import claim_workflow
    from apps.event_reimbursements.models import ReimbursementClaim
    from apps.events.services_checkin import mark_attended_with_event
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import accepted, receipt
    world = reimb_world(patch, end - 5 * DAY)
    award = accepted(world)
    freeze(patch, world.event.starts_at + HOUR)
    mark_attended_with_event(award.request.registration, actor=world.manager, source="qr")
    freeze(patch, end - HOUR)
    fresh(world)
    claim = ReimbursementClaim.objects.create(award=award, event=world.event, member=world.owner, effective_due_at=due)
    line = claim_line(world, receipt(world, claim, 10000), 10000)
    if drafted or submitted:
        claim_workflow.save_draft(event_id=world.event.pk, actor=world.owner, request=world.member_session, data=cmd(claim.version, lines=[line]))
        claim.refresh_from_db()
    if submitted:
        claim_workflow.submit(event_id=world.event.pk, actor=world.owner, request=world.member_session, data=cmd(claim.version, current_revision=None))
        claim.refresh_from_db()
    return world, claim, line


def save_draft(invoke, case, patch):
    from tests.event_reimbursements.conftest import cmd
    end, probes = edges(case)
    for at, live in zip(probes, LIVE, strict=True):
        world, claim, line = claim_world(patch, end, due=end)
        freeze(patch, at)
        fresh(world)
        code = refused(lambda: invoke(event_id=world.event.pk, actor=world.owner, request=world.member_session, data=cmd(claim.version, lines=[line])))
        assert (code is None) is live and (live or code == "claim_closed"), (case.name, at, code)


def submit(invoke, case, patch):
    from tests.event_reimbursements.conftest import cmd
    end, probes = edges(case)
    for at, live in zip(probes, LIVE, strict=True):
        world, claim, line = claim_world(patch, end, due=end, drafted=True)
        freeze(patch, at)
        fresh(world)
        code = refused(lambda: invoke(event_id=world.event.pk, actor=world.owner, request=world.member_session,
                                      data=cmd(claim.version, current_revision=None)))
        claim.refresh_from_db()
        assert (code is None) is live and (live or code == "claim_closed"), (case.name, at, code)
        assert (claim.current_revision_id is not None) is live, (case.name, at, claim.state)


def extend(invoke, case, patch):
    from tests.event_reimbursements.conftest import cmd
    end, probes = edges(case)
    for at, live in zip(probes, LIVE, strict=True):
        world, claim, line = claim_world(patch, end, due=end - 2 * HOUR)
        freeze(patch, at)
        fresh(world)
        code = refused(lambda: invoke(request=world.finance, event_id=world.event.pk, claim_id=claim.pk,
                                      data=cmd(claim.version, due_revision=claim.due_revision, due_at=end, reason_code="approved", note="")))
        claim.refresh_from_db()
        assert (code is None) is live and (live or code == "invalid_deadline"), (case.name, at, code)
        assert (claim.effective_due_at == end) is live, (case.name, at, claim.effective_due_at)


def decide(invoke, case, patch):
    from tests.event_reimbursements.helpers import decision_data
    end, probes = edges(case)
    for at in probes:
        world, claim, line = claim_world(patch, end, due=end + DAY, submitted=True)
        freeze(patch, at)
        fresh(world)
        data = decision_data(world, claim, line["line_uuid"], 0, outcome="rejected")
        invoke(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data)
        claim.refresh_from_db()
        assert claim.current_decision.decided_at == at and claim.appeal_due_at == at + timedelta(days=7), (case.name, at, claim.appeal_due_at)


def appeal(invoke, case, patch):
    from apps.event_reimbursements import claim_workflow
    from apps.event_reimbursements.models import ReimbursementClaim
    from tests.event_reimbursements.conftest import cmd
    from tests.event_reimbursements.helpers import decision_data
    end, probes = edges(case)
    for at, live in zip(probes, LIVE, strict=True):
        world, claim, line = claim_world(patch, end, due=end + DAY, submitted=True)
        data = decision_data(world, claim, line["line_uuid"], 0, outcome="rejected")
        claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data)
        ReimbursementClaim.objects.filter(pk=claim.pk).update(appeal_due_at=end)
        claim.refresh_from_db()
        freeze(patch, at)
        fresh(world)
        code = refused(lambda: invoke(event_id=world.event.pk, actor=world.owner, request=world.member_session,
                                      data=cmd(claim.version, current_revision=claim.current_revision_id, statement="Please review again")))
        claim.refresh_from_db()
        assert (code is None) is live and (live or code == "appeal_closed"), (case.name, at, code)
        assert claim.appeal_used is live, (case.name, at)


_W, _C, _D = "event_reimbursements.claim_workflow", "event_reimbursements.claim_commands", "event_reimbursements.claim_decisions"
CASES = {
    key(_W, "save_draft"): callable_case(key(_W, "save_draft"), save_draft),
    key(_W, "submit"): callable_case(key(_W, "submit"), submit),
    key(_W, "appeal"): callable_case(key(_W, "appeal"), appeal),
    key(_C, "extend"): callable_case(key(_C, "extend"), extend),
    key(_D, "decide"): callable_case(key(_D, "decide"), decide),
}
DATABASE_CASES = set()
TRANSACTIONAL_CASES = set(CASES)
