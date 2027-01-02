"""Decision 980 (COMP-4): membership pause (freeze), every charge seam, access, date shift and refusals."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit.models import AuditLog
from apps.makerspaces import membership_freeze, membership_freeze_services as services
from apps.makerspaces.membership_freeze_sweeps import run_freeze_resumes
from apps.makerspaces.membership_plan_payment_mode import rail_blocked
from apps.makerspaces.membership_plan_services import create_term, run_membership_renewals
from apps.makerspaces.membership_renewal_charges import raise_renewal
from apps.makerspaces.membership_term_charges import raise_term_start
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
from apps.makerspaces.models_membership_terms import MembershipTermStatusEvent
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.makerspaces.request_access import require_current_term
from apps.payments.models import Payment
from apps.presence.guard import MemberPresenceRequired, MembershipPaused
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]


def staff_url(space, membership):
    return reverse("admin-membership-pause", kwargs={"makerspace_id": space.pk, "pk": membership.pk})


def member_url(space):
    return reverse("member-membership-pause", kwargs={"makerspace_id": space.pk})


def tomorrow_plus(days):
    return (timezone.now() + timedelta(days=days)).date().isoformat()


@pytest.fixture
def world():
    space = live_space("freeze-space", MODULE_KEYS)
    admin = make_staff(space, username="freeze-admin")
    user = make_member(space, username="freeze-member")
    membership = MakerspaceMembership.objects.get(user=user, makerspace=space)
    plan = MembershipPlan.objects.create(
        makerspace=space, name="Monthly", interval="custom_days", custom_days=30, amount=Decimal("10.00"),
        currency="usd", auto_renew=True, renewal_open_days=14)
    term = create_term(admin, membership, plan, starts_at=timezone.now() - timedelta(days=5),
                       price=plan.amount)
    return space, admin, authenticated_client(admin), user, membership, plan, term


def start(client, space, membership, days=10, **extra):
    return client.post(staff_url(space, membership), {"resume_on": tomorrow_plus(days), **extra}, format="json")


def test_staff_pause_and_resume_are_audited(world):
    space, admin, client, _, membership, _, term = world
    response = start(client, space, membership, reason="Travelling")
    assert response.status_code == 201, response.content
    assert response.data["status"] == "active" and response.data["requested_by_member"] is False
    assert membership_freeze.is_frozen(membership)
    resumed = client.delete(staff_url(space, membership))
    assert resumed.status_code == 200 and resumed.data["status"] == "resumed"
    assert not membership_freeze.is_frozen(membership)
    actions = set(AuditLog.objects.filter(makerspace=space, action__startswith="membership.freeze_")
                  .values_list("action", flat=True))
    assert actions == {"membership.freeze_started", "membership.freeze_ended"}


def test_one_active_pause_only_and_a_current_term_is_required(world):
    space, admin, client, _, membership, _, term = world
    assert start(client, space, membership).status_code == 201
    assert start(client, space, membership).status_code == 400  # already paused
    client.delete(staff_url(space, membership))
    MembershipTerm.objects.filter(pk=term.pk).update(plan_type="lifetime")
    assert start(client, space, membership).status_code == 400  # a lifetime term cannot be paused
    MembershipTerm.objects.filter(pk=term.pk).update(plan_type="rolling", status="expired")
    assert start(client, space, membership).status_code == 400  # no current term


def test_resume_day_must_be_after_today_and_within_a_year(world):
    space, _, client, _, membership, _, _ = world
    assert start(client, space, membership, days=0).status_code == 400
    assert start(client, space, membership, days=-3).status_code == 400
    assert start(client, space, membership, days=400).status_code == 400
    assert client.post(staff_url(space, membership), {}, format="json").status_code == 400


def test_refusals_403_404_and_switch_off(world):
    space, _, client, _, membership, _, _ = world
    reader = make_staff(space, username="freeze-reader", role_slug="inventory_manager")
    assert start(authenticated_client(reader), space, membership).status_code == 403
    other = live_space("freeze-other", MODULE_KEYS)
    outsider = authenticated_client(make_staff(other, username="freeze-outsider"))
    assert start(outsider, space, membership).status_code in (403, 404)
    assert MembershipFreeze.objects.count() == 0
    space.enabled_features = [f for f in space.enabled_features if f != "membership.freeze"]
    space.save()
    assert start(client, space, membership).status_code == 404
    assert client.get(reverse("admin-membership-pauses", kwargs={"makerspace_id": space.pk})).status_code == 404


def test_member_self_service_needs_its_own_switch(world):
    space, _, _, user, membership, _, _ = world
    member_client = authenticated_client(user)
    body = {"resume_on": tomorrow_plus(7)}
    space.enabled_features = [f for f in space.enabled_features if f != "membership.freeze_self_service"]
    space.save()
    state = member_client.get(member_url(space))
    assert state.status_code == 200 and state.data["can_start"] is False and state.data["pause"] is None
    assert member_client.post(member_url(space), body, format="json").status_code == 404
    space.enabled_features = sorted({*space.enabled_features, "membership.freeze_self_service"})
    space.save()
    created = member_client.post(member_url(space), body, format="json")
    assert created.status_code == 201 and created.data["requested_by_member"] is True
    assert member_client.get(member_url(space)).data["pause"]["id"] == created.data["id"]
    # Resuming early stays possible even if self-service is switched off afterwards.
    space.enabled_features = [f for f in space.enabled_features if f != "membership.freeze_self_service"]
    space.save()
    assert member_client.delete(member_url(space)).status_code == 200
    assert not membership_freeze.is_frozen(membership)


def test_a_member_cannot_pause_someone_else_or_read_another_space(world):
    space, _, client, _, membership, _, _ = world
    stranger = make_member(live_space("freeze-stranger-space", MODULE_KEYS), username="freeze-stranger")
    assert authenticated_client(stranger).get(member_url(space)).status_code == 404
    peer = make_member(space, username="freeze-peer")
    with pytest.raises(PermissionDenied):
        services.start_freeze(peer, space.pk, membership.pk, resume_on=(timezone.now() + timedelta(days=5)).date())
    assert MembershipFreeze.objects.count() == 0


def test_resume_moves_the_term_and_later_terms_and_writes_history(world):
    space, admin, client, _, membership, plan, term = world
    successor = create_term(admin, membership, plan, price=plan.amount)  # opens after the current term
    old_end, old_next_start, old_next_end = term.ends_at, successor.starts_at, successor.ends_at
    assert start(client, space, membership, days=20).status_code == 201
    freeze = MembershipFreeze.objects.get()
    MembershipFreeze.objects.filter(pk=freeze.pk).update(starts_at=timezone.now() - timedelta(days=10))
    result = client.delete(staff_url(space, membership))
    assert result.status_code == 200
    freeze.refresh_from_db()
    span = timedelta(seconds=freeze.shifted_seconds)
    assert timedelta(days=10) <= span < timedelta(days=10, minutes=5)
    term.refresh_from_db()
    successor.refresh_from_db()
    near = lambda actual, expected: abs(actual - expected) < timedelta(seconds=1)  # shifted_seconds is truncated
    assert near(term.ends_at, old_end + span)
    assert near(successor.starts_at, old_next_start + span) and near(successor.ends_at, old_next_end + span)
    assert MembershipTermStatusEvent.objects.filter(term=term, status="extended").exists()
    assert term.starts_at < term.ends_at


def test_no_charge_is_raised_while_paused_and_charges_resume_after(world):
    space, admin, client, _, membership, _, term = world
    start(client, space, membership)
    assert raise_term_start(admin, term) is None
    assert raise_renewal(term) == "skipped"
    assert Payment.objects.count() == 0
    with pytest.raises(ValidationError):  # staff cannot open a new term under a pause
        create_term(admin, membership, term.plan)
    client.delete(staff_url(space, membership))
    assert raise_term_start(admin, term) is not None
    assert Payment.objects.filter(subject_type="membership_term_start").count() == 1


def test_the_renewal_sweep_leaves_a_paused_term_alone(world):
    space, _, client, _, membership, _, term = world
    start(client, space, membership)
    MembershipTerm.objects.filter(pk=term.pk).update(ends_at=timezone.now() - timedelta(days=1),
                                                     starts_at=timezone.now() - timedelta(days=31))
    counts = run_membership_renewals()
    term.refresh_from_db()
    assert term.status == "active" and Payment.objects.count() == 0
    assert counts["expired"] == 0 and counts["charged"] == 0


def test_borrowing_is_refused_while_paused_whatever_the_lapse_flag_says(world):
    space, _, client, _, membership, _, _ = world
    assert space.lapsed_members_cannot_borrow is False
    require_current_term(space, membership)  # fine before the pause
    start(client, space, membership)
    with pytest.raises(MemberPresenceRequired):
        require_current_term(space, membership)
    client.delete(staff_url(space, membership))
    require_current_term(space, membership)


def test_a_pause_refuses_booking_and_check_in_here_only_and_resuming_restores_both(world):
    """persona-fx-borrowers F10 (decision 2124)."""
    from apps.bookings.access import require_booking_account
    from apps.presence.policy import PresenceError
    from apps.presence.services import staff_check_in
    space, admin, client, user, membership, _, _ = world
    elsewhere = live_space("freeze-elsewhere", MODULE_KEYS)
    MakerspaceMembership.objects.create(user=user, makerspace=elsewhere, status="active", role="custom",
                                       assigned_role=elsewhere.roles.get(slug="member"))
    assert start(client, space, membership, reason="Late returns").status_code == 201
    with pytest.raises(MembershipPaused):
        require_booking_account(user, space)
    with pytest.raises(PresenceError) as refused:
        staff_check_in(admin, user, space, 60)
    assert refused.value.detail["code"] == "membership_paused"
    assert require_booking_account(user, elsewhere).membership.makerspace_id == elsewhere.pk
    assert client.delete(staff_url(space, membership)).status_code == 200
    assert require_booking_account(user, space).membership == membership
    assert staff_check_in(admin, user, space, 60).ended_at is None


def test_the_accountability_row_names_the_membership_to_pause(world):
    from apps.hardware_requests.models import HardwareRequest, RequesterAccountability
    from apps.operations.accountability import accountability_data, inventory_read_view
    space, admin, _, user, membership, _, _ = world
    loan = HardwareRequest.objects.create(makerspace=space, requester=user, status="returned")
    RequesterAccountability.objects.create(makerspace=space, requester=user, request=loan, created_by=admin,
                                           issue_type="damaged", quantity=1)
    [row] = accountability_data(space.pk, viewer=admin)["repeat_offenders"]
    assert row["membership_id"] == membership.pk
    [row] = inventory_read_view(space.pk, viewer=admin)["repeat_offenders"]
    assert "membership_id" not in row


def test_no_online_rail_is_minted_for_a_paused_renewal(world):
    space, admin, client, _, membership, _, term = world
    payment = raise_term_start(admin, term)
    before = rail_blocked(payment.pk)
    start(client, space, membership)
    assert rail_blocked(payment.pk) is True
    client.delete(staff_url(space, membership))
    assert rail_blocked(payment.pk) is before


def test_the_sweep_resumes_due_pauses_automatically(world):
    space, _, client, _, membership, _, term = world
    start(client, space, membership, days=5)
    MembershipFreeze.objects.update(starts_at=timezone.now() - timedelta(days=4),
                                    resume_at=timezone.now() - timedelta(minutes=1))
    assert run_freeze_resumes()["resumed"] == 1
    freeze = MembershipFreeze.objects.get()
    assert freeze.status == "resumed" and freeze.resumed_by is None
    assert AuditLog.objects.filter(makerspace=space, action="membership.freeze_ended",
                                   meta__automatic=True).count() == 1
    assert run_freeze_resumes()["resumed"] == 0  # idempotent
    # A space that switched the feature off is not swept: nothing is enforced there either.
    start(client, space, membership, days=5)
    MembershipFreeze.objects.filter(status="active").update(
        starts_at=timezone.now() - timedelta(days=4), resume_at=timezone.now() - timedelta(minutes=1))
    space.enabled_features = [f for f in space.enabled_features if f != "membership.freeze"]
    space.save()
    assert run_freeze_resumes()["resumed"] == 0
    assert not membership_freeze.is_frozen(membership)  # inert while the switch is off


def test_member_notices_at_pause_and_resume_come_from_the_members_own_rows(world):
    space, _, client, _, membership, _, _ = world
    now = timezone.now()
    assert membership_freeze.freeze_notices(membership, now) == []
    start(client, space, membership)
    paused = membership_freeze.freeze_notices(membership, now)
    assert [row["event"] for row in paused] == ["membership_paused"]
    client.delete(staff_url(space, membership))
    resumed = membership_freeze.freeze_notices(membership, timezone.now())
    assert [row["event"] for row in resumed] == ["membership_resumed"]
    other = MakerspaceMembership.objects.get(user=make_member(space, username="freeze-bystander"), makerspace=space)
    assert membership_freeze.freeze_notices(other, now) == []  # never another member's pause


def test_staff_list_filters_by_status(world):
    space, _, client, _, membership, _, _ = world
    start(client, space, membership)
    url = reverse("admin-membership-pauses", kwargs={"makerspace_id": space.pk})
    assert client.get(url).data["count"] == 1
    assert client.get(url, {"status": "resumed"}).data["count"] == 0
    assert client.get(url, {"status": "active"}).data["results"][0]["member_name"]
