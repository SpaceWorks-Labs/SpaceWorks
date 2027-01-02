"""A1 policy-only effects have real consumers; no invented module-off 404s."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.minors_guard import require_minor_clearance
from tests.admin_api.route_helpers_cx11a_a1 import Command, model, outsiders, setup, snapshot
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes, no_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["membership", "member_accounts", "membership.minors"])
def test_community_policy_read_retains_policy_and_minor_clearance_consumer(native, switch):
    world = setup(native)
    space, actor, client, foreign, memberships = world
    user = memberships[0].user
    model("MinorProfile").objects.create(makerspace=space, user=user, declared_under_age=True)
    policy = model("CommunityPolicy").objects.create(makerspace=space, minors_admitted=False)
    def inspect(response):
        assert (response.data["minors_admitted"], response.data["adult_age"]) == (False, 18)
    command = Command("admin-community-policy", "get", {"makerspace_id": space.pk}, {}, inspect)
    for phase in ("on", "off", "restored"):
        if phase == "off":
            field, original = disable(space, switch)
        elif phase == "restored":
            restore(space, field, original)
        outsiders(command, foreign, native)
        with no_domain_writes():
            response = command.send(client)
        expected = (404, "module_disabled") if phase == "off" and switch != "membership.minors" else (200, None)
        assert response_pair(response) == expected
        if expected[0] == 200:
            inspect(response)
        space.refresh_from_db()
        retained = snapshot(space)
        with no_writes():
            if phase == "off":
                assert require_minor_clearance(user, space, "borrow") is None
            else:
                from apps.makerspaces.community_policy import CommunityError
                with pytest.raises(CommunityError) as caught:
                    require_minor_clearance(user, space, "borrow")
                assert (caught.value.status_code, caught.value.detail["code"]) == (403, "minor_not_admitted")
        assert snapshot(space) == retained
        policy.refresh_from_db()
        assert policy.minors_admitted is False


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["charges.enabled", "charges.membership", "membership.volunteer_credit",
                                   "payments", "payments.enabled", "payments.membership"])
def test_open_paid_term_records_debt_or_disabled_policy_without_losing_prior_debt(native, switch):
    world = setup(native)
    space, actor, client, foreign, memberships = world
    plan = model("MembershipPlan").objects.create(makerspace=space, name="Paid consumer plan",
        interval="monthly", amount=50, currency="usd")
    # A retained, available credit makes the volunteer switch observable at the charge seam.
    credits = [model("VolunteerCredit").objects.create(makerspace=space, member=m.user, kind="discount",
        amount=5, currency="usd") for m in memberships]
    url = reverse("admin-membership-terms", kwargs={"pk": memberships[0].pk})
    command = Command("admin-membership-terms", "post", {"pk": memberships[0].pk}, {"plan_id": plan.pk}, lambda r: None, 201)
    outsiders(command, foreign, native)
    first = client.post(url, {"plan_id": plan.pk}, format="json")
    assert response_pair(first) == (201, None), first.data
    first_term = model("MembershipTerm").objects.get(pk=first.data["id"])
    first_payment = model("Payment", "payments").objects.get(subject_type="membership_term_start", subject_id=first_term.pk)
    assert (first_term.price, first_payment.amount, first_payment.status, first_payment.provider) == (50, 45, "pending", "unclaimed")
    assert AuditLog.objects.get(action="membership.term_created", target_id=str(first_term.pk)).meta == {
        "membership_id": memberships[0].pk, "plan_id": plan.pk, "term_id": first_term.pk}
    assert AuditLog.objects.get(action="membership.term_charge_raised", target_id=str(first_term.pk)).meta == {
        "membership_id": memberships[0].pk, "term_id": first_term.pk, "payment_id": first_payment.pk}
    credits[0].refresh_from_db()
    assert (credits[0].status, credits[0].applied_amount, credits[0].applied_payment_id) == ("used", 5, first_payment.pk)
    first_values = model("Payment", "payments").objects.filter(pk=first_payment.pk).values().get()
    first_credit = model("VolunteerCredit").objects.filter(pk=credits[0].pk).values().get()
    original = None
    for phase in ("off", "restored"):
        if phase == "off":
            field, original = disable(space, switch)
        else:
            restore(space, field, original)
        outsiders(command, foreign, native)
        membership = memberships[1] if phase == "off" else memberships[0]
        response = client.post(reverse("admin-membership-terms", kwargs={"pk": membership.pk}), {"plan_id": plan.pk}, format="json")
        assert response_pair(response) == (201, None), response.data
        term = model("MembershipTerm").objects.get(pk=response.data["id"])
        assert (term.price, term.status, term.membership_id) == (50, "active", membership.pk)
        debt = model("Payment", "payments").objects.filter(subject_type="membership_term_start", subject_id=term.pk)
        if phase == "off" and switch in {"charges.enabled", "charges.membership"}:
            assert list(debt) == []
            credits[1].refresh_from_db()
            assert (credits[1].status, credits[1].applied_payment_id) == ("available", None)
            assert AuditLog.objects.filter(action="membership.term_charge_raised", target_id=str(term.pk)).count() == 0
        else:
            expected = 50 if phase == "restored" or switch == "membership.volunteer_credit" else 45
            assert list(debt.values_list("amount", "provider", "status")) == [(expected, "unclaimed", "pending")]
            payment = debt.get()
            assert AuditLog.objects.get(action="membership.term_charge_raised", target_id=str(term.pk)).meta == {
                "membership_id": membership.pk, "term_id": term.pk, "payment_id": payment.pk}
            if switch == "membership.volunteer_credit" and phase == "off":
                credits[1].refresh_from_db()
                assert (credits[1].status, credits[1].applied_payment_id) == ("available", None)
        assert AuditLog.objects.filter(action="membership.term_created", target_id=str(term.pk), actor=actor, makerspace=space).count() == 1
        assert model("Payment", "payments").objects.filter(pk=first_payment.pk).values().get() == first_values
        assert model("VolunteerCredit").objects.filter(pk=credits[0].pk).values().get() == first_credit


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("switch", ["membership", "member_accounts", "membership.units", "membership.unit_scoped_staff"])
def test_saved_staff_unit_scope_lifts_off_and_narrows_same_roster_after_restoring(native, switch):
    world = setup(native)
    space, actor, client, foreign, memberships = world
    for i, membership in enumerate(memberships):
        unit = model("MemberUnit").objects.create(makerspace=space, name=f"Scope consumer {i}",
            slug=f"scope-{i}", code=f"S{i}", path=f"/S{i}/")
        model("MembershipUnit").objects.create(makerspace=space, membership=membership, unit=unit)
        if i == 0:
            staff = model("MakerspaceMembership").staff_tracks.get(makerspace=space, user=actor)
            model("StaffUnitScope").objects.create(makerspace=space, membership=staff, unit=unit)
    command = Command("admin-memberships-roster", "get", {}, {"makerspace_id": space.pk}, lambda r: None)
    retained = snapshot(space)
    for phase in ("on", "off", "restored"):
        if phase == "off":
            field, original = disable(space, switch)
        elif phase == "restored":
            restore(space, field, original)
        outsiders(command, foreign, native)
        with no_domain_writes():
            response = command.send(client)
        assert response_pair(response) == (200, None)
        expected = {m.pk for m in memberships} if phase == "off" else {memberships[0].pk}
        assert (response.data["count"], {r["id"] for r in response.data["results"]}) == (len(expected), expected)
        assert snapshot(space) == retained


@pytest.mark.parametrize("switch", ["membership", "member_accounts", "membership.join_funnel", "events"])
def test_saved_join_followup_policy_stops_worker_reservations_and_restores_same_attendee(switch):
    from datetime import timedelta
    from django.utils import timezone
    from tests.events.checkin_helpers import make_event
    from apps.events.join_followup import send_join_followups

    world = setup(False)
    space = world[0]
    now = timezone.now()
    model("CommunityPolicy").objects.create(makerspace=space, join_followup_enabled=True, join_followup_delay_hours=24)
    event = make_event(space)
    event.starts_at, event.ends_at = now - timedelta(hours=72), now - timedelta(hours=48)
    event.save(update_fields=["starts_at", "ends_at"])
    attendees = []
    for i in range(2):
        visitor = model("User", "accounts").objects.create_user(username=f"a1-followup-{i}",
            email=f"a1-followup-{i}@example.test", access_status="active")
        attendees.append(model("EventRegistration", "events").objects.create(event=event, member=visitor,
            name=f"Followup visitor {i}", email=visitor.email, phone="1234567890",
            status="attended" if i == 0 else "registered"))
    assert send_join_followups(now) == 1
    envelopes = model("NotificationEnvelope", "integrations").objects.filter(source_kind="events.join_followup")
    assert list(envelopes.values_list("source_id", "recipient_id")) == [(str(attendees[0].pk), attendees[0].member_id)]
    first = list(envelopes.values())
    type(attendees[1]).objects.filter(pk=attendees[1].pk).update(status="attended")
    retained = snapshot(space)
    field, original = disable(space, switch)
    try:
        with no_writes():
            assert send_join_followups(now) == 0
        assert snapshot(space) == retained
    finally:
        restore(space, field, original)
    assert send_join_followups(now) == 1
    assert sorted(envelopes.values_list("source_id", "recipient_id")) == sorted(
        (str(row.pk), row.member_id) for row in attendees)
    assert list(envelopes.filter(pk=first[0]["id"]).values()) == first
    retained = snapshot(space)
    with no_writes():
        assert send_join_followups(now) == 0
    assert snapshot(space) == retained
