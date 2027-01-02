"""A1 policy consumers: membership queue, refund suggestion and event-hour import."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from tests.admin_api.route_helpers_cx11a_a1 import (
    Command, cycle, model, outsiders, role, setup, snapshot, success,
)
from tests.events.checkin_helpers import make_event
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["membership", "member_accounts"])
def test_membership_request_queue_hides_community_requests_off_and_restores_same_request(native, switch):
    world = setup(native)
    space, actor, client, foreign, memberships = world
    row = model("MembershipRequest").objects.create(makerspace=space, user=memberships[0].user,
        kind="request", state="requested", assigned_role=role(space))
    def inspect(response):
        assert response.data["count"] == 1
        assert [(r["id"], r["state"]) for r in response.data["results"]] == [(row.pk, "requested")]
    command = Command("admin-membership-requests", "get", {}, {"makerspace_id": space.pk}, inspect)
    success(command, client, actor, space)
    retained = snapshot(space)
    field, original = disable(space, switch)
    try:
        outsiders(command, foreign, native)
        with no_domain_writes():
            response = command.send(client)
        # A7: the queue is core RBAC; only staff invitations remain visible while membership is off.
        assert response_pair(response) == (200, None)
        assert (response.data["count"], response.data["results"]) == (0, [])
        assert snapshot(space) == retained
    finally:
        restore(space, field, original)
    outsiders(command, foreign, native)
    success(command, client, actor, space)
    assert snapshot(space) == retained


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["membership", "member_accounts", "payments", "finance.ledger", "charges.membership"])
def test_membership_refund_suggestion_remains_readable_without_optional_rail_or_domain(native, switch):
    world = setup(native)
    space, actor, _, _, memberships = world
    plan = model("MembershipPlan").objects.create(makerspace=space, name="Refund plan", interval="monthly", amount=100)
    model("RefundPolicy", "payments").objects.create(makerspace=space, area="membership", full_within_days=10)
    commands = []
    for membership in [*memberships, memberships[0]]:
        term = model("MembershipTerm").objects.create(membership=membership, plan=plan,
            starts_at=timezone.now() - timedelta(days=1), ends_at=timezone.now() + timedelta(days=29), price=100)
        payment = model("Payment", "payments").objects.create(makerspace=space, member=membership.user,
            subject_type="membership_term_start", subject_id=term.pk, amount=100, currency="usd",
            status="paid_offline", provider="unclaimed", created_by=actor)
        case = model("RefundCase", "payments").objects.create(payment=payment, kind="request", area="membership",
            reason_code="membership_cancelled", requested_by=membership.user)
        def inspect(response, case=case, payment=payment):
            assert {**response.data, "suggested_amount": Decimal(response.data["suggested_amount"])} == {
                                    "applies": True, "suggested_amount": Decimal("100"), "currency": "usd",
                                    "band": "full", "rule": "policy"}
            case.refresh_from_db()
            payment.refresh_from_db()
            assert (case.status, case.refund_id, payment.status) == ("open", None, "paid_offline")
            assert model("Refund", "payments").objects.filter(payment=payment).count() == 0
        commands.append(Command("admin-refund-case-membership-suggestion", "get",
            {"makerspace_id": space.pk, "case_id": case.pk}, {}, inspect))
    # This reads the permanent ledger (decision 68, ledger/rail invariant), never moves money.
    cycle(world, native, switch, commands, core=True)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["membership", "member_accounts", "membership.volunteer_credit", "events", "events.volunteering"])
def test_verified_event_hours_import_retains_source_and_stops_disabled_effect_before_writes(native, switch):
    world = setup(native)
    space, actor, client, foreign, memberships = world
    event = make_event(space)
    posting = model("EventRolePosting", "events").objects.create(event=event, makerspace=space,
        role="volunteer", title="Real shift", opens_at=timezone.now(), closes_at=event.ends_at)
    sources = []
    for i, membership in enumerate(memberships):
        assignment = model("EventRoleAssignment", "events").objects.create(event=event, makerspace=space,
            member=membership.user, role="volunteer", posting=posting, state="approved", approved_by=actor)
        shift = model("EventShift", "events").objects.create(event=event, makerspace=space, posting=posting,
            starts_at=event.starts_at, ends_at=event.ends_at, signup_deadline=event.starts_at, task=f"Retained shift {i}")
        signup = model("EventShiftSignup", "events").objects.create(event=event, makerspace=space,
            shift=shift, assignment=assignment, member=membership.user, state="approved")
        sources.append(model("EventContributionHours", "events").objects.create(event=event, makerspace=space,
            signup=signup, minutes=60, state="verified" if i == 0 else "pending"))
    def inspect(response):
        assert response.data == {"created": 1}
    command = Command("admin-volunteer-hours-import", "post", {"makerspace_id": space.pk}, {}, inspect,
                      audit="membership.volunteer_hours_imported")
    outsiders(command, foreign, native)
    success(command, client, actor, space)
    # A fresh verified source coexists with the retained successful import before switching off.
    type(sources[1]).objects.filter(pk=sources[1].pk).update(state="verified")
    first = model("VolunteerHourEntry").objects.get(makerspace=space, source_ref=sources[0].pk)
    first_values = model("VolunteerHourEntry").objects.filter(pk=first.pk).values().get()
    retained = snapshot(space)
    field, original = disable(space, switch)
    try:
        outsiders(command, foreign, native)
        for _ in range(2):
            with no_domain_writes():
                response = command.send(client)
            if switch in {"events", "events.volunteering"}:
                # Adapter policy: skip with zero created, not a fictitious route 404.
                assert response_pair(response) == (200, None)
                assert response.data == {"created": 0}
            else:
                assert response_pair(response) == (404, "feature_disabled" if "." in switch else "module_disabled")
        assert snapshot(space) == retained
    finally:
        restore(space, field, original)
    assert snapshot(space) == retained
    outsiders(command, foreign, native)
    success(command, client, actor, space)
    assert model("VolunteerHourEntry").objects.filter(pk=first.pk).values().get() == first_values
    assert list(model("VolunteerHourEntry").objects.filter(makerspace=space).order_by("source_ref").values_list(
        "member_id", "source", "source_ref", "status", "minutes")) == [
        (m.user_id, "event_shift", s.pk, "pending", 60) for m, s in zip(memberships, sources)]
    retained = snapshot(space)
    with no_domain_writes():
        # Replay may take a lock, but cannot add a row or duplicate the import audit.
        response = command.send(client)
    assert response_pair(response) == (200, None)
    assert response.data == {"created": 0}
    assert snapshot(space) == retained
