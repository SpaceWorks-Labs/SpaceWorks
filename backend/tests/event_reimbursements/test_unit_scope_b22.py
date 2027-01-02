"""backend-B22 F4 (decision 2196) and self-decisions (rule of 2187) on the reimbursement staff queues (PostgreSQL)."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import reauthentication
from apps.accounts.models import User
from apps.event_reimbursements import award_workflow, claim_workflow
from apps.event_reimbursements.models import GrantAward, GrantRequest
from apps.event_reimbursements.projections import member_summary
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
from apps.payments.event_payouts.errors import PayoutError
from tests.accounts.account_factories import grant_staff_role, make_membership, make_staff
from tests.accounts.test_reauthentication import PASSWORD, request as session_request

from .conftest import cmd
from .helpers import accepted, decision_data, requested, submitted

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def scoped(world):
    """A finance-holding manager limited to unit North, and the world's owner outside it."""
    space = world.space
    space.enabled_modules = sorted({*space.enabled_modules, "member_accounts", "membership"})
    space.enabled_features = sorted({*space.enabled_features, "membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    reader = make_staff(space, username=f"north-{uuid4().hex[:8]}", password=PASSWORD)
    unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", path="/N/")
    StaffUnitScope.objects.create(makerspace=space, unit=unit,
                                  membership=MakerspaceMembership.staff_tracks.get(makerspace=space, user=reader))
    session = session_request(reader)
    reauthentication.verify(session, password=PASSWORD)
    client = APIClient()
    client.force_authenticate(reader, token=session.auth)

    def admit(member):
        MembershipUnit.objects.create(makerspace=space, unit=unit, membership=make_membership(member, space))

    return SimpleNamespace(client=client, reader=reader, session=session, admit=admit)


def _answer(response):
    return response.status_code, response.json()


def _url(world, kind, **ids):
    return reverse(f"admin-event-reimbursement-{kind}", kwargs={"pk": world.event.pk, **ids})


def test_out_of_unit_requests_and_claims_are_absent_and_answer_like_missing(world, scoped, monkeypatch):
    claim, _asset, _line = submitted(world, monkeypatch)
    session = session_request(scoped.reader)
    reauthentication.verify(session, password=PASSWORD)
    scoped.client.force_authenticate(scoped.reader, token=session.auth)
    lists = [_url(world, "request-list"), _url(world, "claim-list")]
    for url in lists:
        body = scoped.client.get(url).json()
        assert body["count"] == 0 and not any(body["state_counts"].values())
    assert _answer(scoped.client.get(_url(world, "claim-detail", claim_id=claim.pk))) == _answer(scoped.client.get(_url(world, "claim-detail", claim_id=999999999)))
    assert scoped.client.get(_url(world, "claim-detail", claim_id=claim.pk)).status_code == 404
    rows = [(name, "claim_id", claim.pk) for name in ("claim-review", "claim-extend", "attendance-attest",
                                                      "receipt-override", "claim-correct-decision")]
    rows += [(name, "request_id", claim.award.request_id) for name in (
        "request-decide", "direct-booking", "direct-booking-cancel")]
    for name, key, pk in rows:
        hidden, missing = (scoped.client.post(_url(world, name, **{key: value}), {}, format="json",
                           headers={"Idempotency-Key": str(uuid4())}) for value in (pk, 999999999))
        assert _answer(hidden) == _answer(missing) and hidden.status_code == 404, name

    scoped.admit(world.owner)
    assert [scoped.client.get(url).json()["count"] for url in lists] == [1, 1]
    assert scoped.client.get(_url(world, "claim-detail", claim_id=claim.pk)).status_code == 200


def _own_session(world):
    """The world's member as a finance holder too, with a fresh staff session."""
    grant_staff_role(world.owner, world.space)
    world.owner = User.objects.get(pk=world.owner.pk)
    session = session_request(world.owner)
    reauthentication.verify(session, password=PASSWORD)
    return session


def test_nobody_awards_themselves(world):
    grant = requested(world)
    world.pool.refresh_from_db()
    with pytest.raises(PayoutError) as refused:
        award_workflow.decide(request=_own_session(world), event_id=world.event.pk, request_id=grant.pk,
            data=cmd(grant.version, expected_award_version=None, expected_pool_version=world.pool.version,
                     outcome="award", amount_minor=10000, currency="INR", reason_code="need_based"))
    assert refused.value.detail["code"] == "self_decision" and refused.value.status_code == 403
    assert not GrantAward.objects.filter(request=grant).exists()
    assert GrantRequest.objects.get(pk=grant.pk).state == "requested"


def test_nobody_decides_their_own_claim(world, monkeypatch):
    claim, _asset, line_id = submitted(world, monkeypatch)
    data = decision_data(world, claim, line_id, 10000)
    with pytest.raises(PayoutError) as refused:
        claim_workflow.decide(request=_own_session(world), event_id=world.event.pk, claim_id=claim.pk, data=data)
    assert refused.value.detail["code"] == "self_decision"
    claim.refresh_from_db()
    assert claim.state == "submitted" and not claim.decisions.exists()


def _switch(world, enabled):
    from apps.event_reimbursements import programme_workflow
    session = session_request(world.manager)
    reauthentication.verify(session, password=PASSWORD)
    world.programme.refresh_from_db(); world.pool.refresh_from_db()
    programme_workflow.configure(request=session, event_id=world.event.pk, data=cmd(world.programme.version,
        policy_revision=world.programme.finance_policy_revision, settings={"enabled": enabled}, pool_id=world.pool.pk,
        expected_pool_version=world.pool.version, budget_delta_minor=0, reason_code="approved"))


def test_a_pause_gives_time_back_to_open_offers_and_unclaimed_awards(world, monkeypatch):
    """F6: offers and accepted awards without a claim move with the pause, like started claims do."""
    from apps.event_reimbursements.accepted_policy import claim_due
    from apps.event_reimbursements.models import ReimbursementWorkItem

    award = accepted(world)
    due, start, snapshot = claim_due(award, world.programme), timezone.now(), award.calculation_snapshot
    _switch(world, False)
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(days=1))
    _switch(world, True)
    award.refresh_from_db(); world.programme.refresh_from_db()
    assert timedelta(hours=23) < claim_due(award, world.programme) - due <= timedelta(days=1, minutes=1)
    assert award.calculation_snapshot == snapshot  # what was accepted stays as evidence
    shown = member_summary(world.event, world.owner)["award"]["claim_due_at"]
    assert shown == award.claim_due_at and shown > due  # the member reads the moved date (r2 F6)
    assert ReimbursementWorkItem.objects.get(award=award, kind="claim_open", state="pending").due_at == world.event.ends_at


def test_a_pause_moves_an_open_offer_but_never_past_the_event(world, monkeypatch):
    grant = requested(world)
    world.pool.refresh_from_db()
    start = timezone.now()
    award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk,
        data=cmd(grant.version, expected_award_version=None, expected_pool_version=world.pool.version, outcome="award",
                 amount_minor=10000, currency="INR", reason_code="need_based", accept_by=start + timedelta(days=1)))
    award = GrantAward.objects.get(request=grant)
    offered_until = award.accept_by
    _switch(world, False)
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(days=2))
    _switch(world, True)
    award.refresh_from_db()
    assert award.state == "offered" and award.accept_by > offered_until + timedelta(hours=47)
    _switch(world, False)
    monkeypatch.setattr(timezone, "now", lambda: start + timedelta(days=3, hours=20))
    _switch(world, True)
    award.refresh_from_db()
    assert award.accept_by == world.event.ends_at - timedelta(microseconds=1)
