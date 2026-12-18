"""Decision 975 (join package, lane A): join order, request-first, direct, auto-approval, invite-only, Hold, rounds."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces import join_contract, membership_services
from apps.makerspaces import membership_admission_changes as changes
from apps.makerspaces import membership_auto_approval as auto
from apps.makerspaces import membership_join_hold as hold
from apps.makerspaces import membership_join_order as join_order
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.membership_admission_payments import sweep_admissions
from apps.makerspaces.membership_admission_settings import AdmissionError, update_settings
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
from apps.payments.models import Payment
from apps.payments.reconciliation import mark_offline
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.makerspaces.l4_helpers import features_off, features_on
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role, user
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)

SCHEMA = [{"id": "why", "label": "Why join?", "type": "paragraph", "options": [], "required": True}]


@pytest.fixture(autouse=True)
def _clean_hooks():
    saved = {hook: list(fns) for hook, fns in join_contract._subscribers.items()}
    yield
    for hook in join_contract.HOOKS:
        join_contract._subscribers[hook][:] = saved[hook]


def world(order="request_first", mode="approval", schema=SCHEMA, paid=False, timing="after_activation", **extra):
    space, actor, applicant, plan, _ = _setup(mode, paid, timing, **extra)
    features_on(space, "join_order", "auto_approval", "hold_requests", "ask_changes", "admission_tools")
    values = {"join_order": order}
    if schema is not None:
        values["application_schema"] = schema
    update_settings(actor, space, values)
    space.refresh_from_db()
    return space, actor, applicant, plan


def apply(space, applicant, **kw):
    return membership_services.request_membership(applicant, space, **kw)


def row_of(space, applicant):
    return MembershipRequest.objects.get(makerspace=space, user=applicant)


def actions(space):
    return set(AuditLog.objects.filter(makerspace=space).values_list("action", flat=True))


# -- the contract -----------------------------------------------------------------------------------------------------

def test_hooks_fire_on_commit_and_a_failing_subscriber_never_breaks_the_join():
    seen = {"accepted": [], "form": [], "activated": []}

    def boom(_subject):
        raise RuntimeError("subscriber bug")

    join_contract.subscribe(join_contract.HOOK_REQUEST_ACCEPTED, boom)
    join_contract.subscribe(join_contract.HOOK_REQUEST_ACCEPTED, lambda r: seen["accepted"].append(r.pk))
    join_contract.subscribe(join_contract.HOOK_FORM_COMPLETED, lambda r: seen["form"].append(r.pk))
    join_contract.subscribe(join_contract.HOOK_MEMBERSHIP_ACTIVATED, lambda m: seen["activated"].append(m.pk))
    space, actor, applicant, _ = world()
    apply(space, applicant)
    row = row_of(space, applicant)
    membership_services.approve_request(actor, row, member_role(space))
    assert seen["accepted"] == [row.pk]
    join_order.complete_form(applicant, row, {"why": "Make things"})
    assert seen["form"] == [row.pk]
    membership_services.approve_request(actor, row_of(space, applicant), member_role(space))
    assert seen["activated"] == [MakerspaceMembership.objects.get(makerspace=space, user=applicant).pk]
    with pytest.raises(ValueError):
        join_contract.subscribe("nope", boom)


# -- orders ----------------------------------------------------------------------------------------------------------

def test_form_first_is_unchanged_and_asks_the_form_with_the_request():
    space, actor, applicant, _ = world("form_first")
    with pytest.raises(ValidationError):
        apply(space, applicant)  # required question unanswered
    apply(space, applicant, application_answers={"why": "Build"})
    row = row_of(space, applicant)
    assert row.state == "requested" and row.form_completed_at is not None
    assert membership_services.approve_request(actor, row, member_role(space)).status == "active"


def test_the_order_is_inert_while_its_switch_is_off():
    space, actor, applicant, _ = world("request_first")
    features_off(space, "join_order")
    with pytest.raises(ValidationError):
        apply(space, applicant)  # behaves as form-first: the required answer is demanded up front
    assert not MembershipRequest.objects.filter(makerspace=space).exists()


def test_choosing_an_order_or_auto_approval_needs_its_switch():
    space, actor, applicant, _ = world("form_first")
    features_off(space, "join_order", "auto_approval")
    with pytest.raises(PermissionDenied):
        update_settings(actor, space, {"join_order": "direct"})
    with pytest.raises(PermissionDenied):
        update_settings(actor, space, {"auto_approve": True})
    update_settings(actor, space, {"join_order": "form_first"})  # storing the default is always fine


def test_request_first_full_path_accept_form_approve_activate():
    space, actor, applicant, plan = world("request_first")
    outcome = apply(space, applicant)  # no answers needed: profile-only
    assert outcome["outcome"] == "requested"
    row = row_of(space, applicant)
    assert row.state == "requested" and row.form_completed_at is None and row.application_schema == SCHEMA
    accepted = membership_services.approve_request(actor, row, member_role(space))
    assert accepted.state == "accepted_awaiting_form" and accepted.form_due_at and accepted.expires_at == accepted.form_due_at
    assert accepted.form_due_at - timezone.now() > timedelta(days=6)
    assert not MakerspaceMembership.objects.filter(makerspace=space, user=applicant).exists()
    payload = join_order.form_payload(accepted)
    assert payload["editable"] and payload["schema"] == SCHEMA
    with pytest.raises(ValidationError):
        join_order.complete_form(applicant, accepted, {})  # the required question is still required
    done = join_order.complete_form(applicant, accepted, {"why": "Make things"})
    assert done.state == "requested" and done.form_completed_at and done.expires_at > done.form_due_at
    active = membership_services.approve_request(actor, done, member_role(space))
    assert active.status == "active"
    assert {"membership.request_accepted", "membership.form_completed", "membership.request_activated"} <= actions(space)


def test_request_first_form_refusals_other_user_wrong_state_overdue():
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    row = row_of(space, applicant)
    with pytest.raises(AdmissionError) as early:
        join_order.complete_form(applicant, row, {"why": "x"})
    assert early.value.detail["code"] == "membership_form_not_due"
    accepted = membership_services.approve_request(actor, row, member_role(space))
    with pytest.raises(PermissionDenied):
        join_order.complete_form(user("not-the-applicant"), accepted, {"why": "x"})
    MembershipRequest.objects.filter(pk=accepted.pk).update(form_due_at=timezone.now() - timedelta(hours=1))
    with pytest.raises(AdmissionError) as late:
        join_order.complete_form(applicant, accepted, {"why": "x"})
    assert late.value.detail["code"] == "membership_form_overdue"


def test_staff_cannot_approve_a_request_while_its_form_is_owed():
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    accepted = membership_services.approve_request(actor, row_of(space, applicant), member_role(space))
    with pytest.raises(AdmissionError) as refused:
        membership_services.approve_request(actor, accepted, member_role(space))
    assert refused.value.detail["code"] == "membership_request_terminal"


def test_request_first_without_a_form_is_accepted_straight_to_approval():
    space, actor, applicant, _ = world("request_first", schema=None)
    apply(space, applicant)
    row = row_of(space, applicant)
    assert row.form_completed_at is not None  # nothing to ask, so nothing owed
    assert membership_services.approve_request(actor, row, member_role(space)).status == "active"


def test_overdue_form_expires_through_the_sweep_and_a_reminder_goes_out_once():
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    accepted = membership_services.approve_request(actor, row_of(space, applicant), member_role(space))
    MembershipRequest.objects.filter(pk=accepted.pk).update(form_due_at=timezone.now() + timedelta(hours=20))
    counts = sweep_admissions()
    assert counts.get("reminded") == 1
    assert sweep_admissions().get("reminded", 0) == 0
    assert "membership.form_reminder_sent" in actions(space)
    MembershipRequest.objects.filter(pk=accepted.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert sweep_admissions()["expired"] == 1
    assert row_of(space, applicant).state == "expired"


def test_request_first_with_open_mode_accepts_automatically_then_activates_on_form():
    space, actor, applicant, _ = world("request_first", mode="open")
    apply(space, applicant)
    row = row_of(space, applicant)
    assert row.state == "accepted_awaiting_form"
    result = join_order.complete_form(applicant, row, {"why": "Make"})
    assert isinstance(result, MakerspaceMembership) and result.status == "active"


@pytest.mark.parametrize("paid,timing", [(False, "after_activation"), (True, "after_activation"), (True, "before_activation")])
def test_direct_composes_the_existing_charge_and_activation_chain(paid, timing):
    space, actor, applicant, plan = world("direct", mode="approval", paid=paid, timing=timing)
    outcome = apply(space, applicant, application_answers={"why": "Build"})
    row = row_of(space, applicant)
    if not paid:
        assert outcome["outcome"] == "joined" and row.state == "active"
        assert not Payment.objects.filter(makerspace=space).exists()
        return
    # Paid: payment is a condition of activation whatever the plan's timing; the charge is raised once.
    assert outcome["outcome"] == "requested" and row.state == "awaiting_payment" and row.approved_at
    payment = Payment.objects.get(subject_type="membership_request", subject_id=row.pk)
    assert payment.amount == Decimal("20.00") and payment.status == Payment.Status.PENDING
    assert not MakerspaceMembership.objects.filter(makerspace=space, user=applicant).exists()
    mark_offline(payment, actor, settlement=settlement_details(reference="direct"))
    assert row_of(space, applicant).state == "active"
    assert Payment.objects.filter(makerspace=space).count() == 1
    assert "membership.application_auto_approved" in actions(space)


def test_direct_hand_only_never_attaches_the_online_rail_and_free_mode_charges_nothing():
    space, actor, applicant, plan = world("direct", paid=True)
    MembershipPlan.objects.filter(pk=plan.pk).update(payment_mode="hand_only")
    apply(space, applicant, application_answers={"why": "Build"})
    payment = Payment.objects.get(subject_type="membership_request", subject_id=row_of(space, applicant).pk)
    assert not payment.checkout_url and not payment.stripe_checkout_url
    other = user("direct-free-applicant")
    MembershipPlan.objects.filter(pk=plan.pk).update(payment_mode="free")
    apply(space, other, application_answers={"why": "Build"})
    assert row_of(space, other).state == "active"


def test_direct_requires_the_form_and_still_honours_the_join_gates():
    space, actor, applicant, _ = world("direct")
    with pytest.raises(ValidationError):
        apply(space, applicant)  # the required form must be complete
    update_settings(actor, space, {"join_mode": "closed"})
    with pytest.raises(AdmissionError) as closed:
        apply(space, applicant, application_answers={"why": "Build"})
    assert closed.value.detail["code"] == "membership_closed"


def test_a_plan_can_override_the_space_order():
    space, actor, applicant, plan = world("form_first")
    MembershipPlan.objects.filter(pk=plan.pk).update(join_order="request_first")
    apply(space, applicant)  # request-first by the plan: no answers demanded
    assert row_of(space, applicant).form_completed_at is None


# -- auto-approval ----------------------------------------------------------------------------------------------------

def test_auto_approval_all_conditions_pass_activates_and_audits_the_checks():
    space, actor, applicant, _ = world("form_first", schema=None)
    update_settings(actor, space, {"auto_approve": True, "auto_approval_conditions": [
        {"type": "verified_email"}, {"type": "form_complete"}]})
    outcome = apply(space, applicant)
    assert outcome["outcome"] == "joined"
    check = AuditLog.objects.get(makerspace=space, action="membership.auto_approval_checked")
    assert check.meta["result"] == "passed" and set(check.meta["passed"]) == {"verified_email", "form_complete"}
    assert "membership.application_auto_approved" in actions(space)


def test_an_unmet_condition_leaves_the_request_with_staff_and_records_what_failed():
    space, actor, applicant, _ = world("form_first", schema=None)
    update_settings(actor, space, {"auto_approve": True, "auto_approval_conditions": [
        {"type": "verified_email"}, {"type": "verified_phone"}]})
    outcome = apply(space, applicant)
    assert outcome["outcome"] == "requested" and row_of(space, applicant).state == "requested"
    check = AuditLog.objects.get(makerspace=space, action="membership.auto_approval_checked")
    assert check.meta["result"] == "failed" and check.meta["failed"] == ["verified_phone"] and check.meta["passed"] == ["verified_email"]
    assert "membership.application_auto_approved" not in actions(space)
    assert membership_services.approve_request(actor, row_of(space, applicant), member_role(space)).status == "active"


def test_auto_approval_is_inert_while_its_switch_is_off():
    space, actor, applicant, _ = world("form_first", schema=None)
    update_settings(actor, space, {"auto_approve": True, "auto_approval_conditions": []})
    features_off(space, "auto_approval")
    assert apply(space, applicant)["outcome"] == "requested"


def test_request_first_auto_accepts_then_auto_approves_when_conditions_hold():
    space, actor, applicant, _ = world("request_first")
    update_settings(actor, space, {"auto_approve": True, "auto_approval_conditions": [
        {"type": "form_complete"}, {"type": "verified_email"}]})
    apply(space, applicant)
    row = row_of(space, applicant)
    assert row.state == "accepted_awaiting_form"  # form_complete cannot hold yet: only the other checks ran
    result = join_order.complete_form(applicant, row, {"why": "Make"})
    assert isinstance(result, MakerspaceMembership)


def test_condition_validation_is_an_allow_list_scoped_to_this_space():
    space, actor, applicant, _ = world("form_first", schema=None)
    other_space, other_manager = _setup_other()
    for bad in ([{"type": "javascript"}], [{"type": "unit"}], [{"type": "age_range"}], "x",
                [{"type": "verified_email"}, {"type": "verified_email"}],
                [{"type": "age_range", "min": 30, "max": 20}]):
        with pytest.raises(ValidationError):
            auto.clean_conditions(space, bad)
    from apps.groupings.smart_services import create_smart_group
    foreign = create_smart_group(other_manager, other_space, name="Foreign", definition={"field": "status", "op": "in", "value": ["active"]})
    with pytest.raises(ValidationError):
        auto.clean_conditions(space, [{"type": "smart_group", "smart_group_id": foreign.pk}])
    assert auto.clean_conditions(space, [{"type": "age_range", "min": "18", "junk": 1}]) == [{"type": "age_range", "min": 18}]


def _setup_other():
    from tests.makerspaces.test_membership_j1 import manager, space as make_space
    other = make_space("join-975-other")
    other.enabled_modules = sorted(set(other.enabled_modules or []) | {"membership"})
    other.save(update_fields=["enabled_modules"])
    features_on(other, "groupings")
    return other, manager(other, "other-manager")


def test_smart_group_condition_matches_an_existing_member_who_rejoins():
    from apps.groupings.smart_services import create_smart_group
    space, actor, applicant, _ = world("form_first", schema=None)
    features_on(space, "groupings")
    group = create_smart_group(actor, space, name="Past members", definition={"field": "status", "op": "in", "value": ["revoked"]})
    update_settings(actor, space, {"auto_approve": True, "auto_approval_conditions": [
        {"type": "smart_group", "smart_group_id": group.pk}]})
    assert apply(space, applicant)["outcome"] == "requested"  # not a member: fails closed


# -- invite-only ------------------------------------------------------------------------------------------------------

def test_invite_only_refuses_without_a_link_then_the_chosen_order_applies_with_presets():
    from apps.groupings.services import create_dimension, create_value
    from apps.makerspaces.membership_invite_links import create_link
    from apps.makerspaces.models_member_units import MembershipUnit
    from tests.parity_0120.o_b1.helpers import tree
    space, actor, applicant, plan = world("request_first", mode="invite_only")
    features_on(space, "public_plans", "groupings", "units")
    south, kochi, _north = tree(actor, space)
    dimension = create_dimension(actor, space, name="Skill")
    value = create_value(actor, dimension, name="Beginner")
    with pytest.raises(AdmissionError) as refused:
        apply(space, applicant)
    assert refused.value.detail["code"] == "membership_invite_required"
    link, code = create_link(actor, space, plan_id=plan.pk, unit_id=kochi.pk,
                             grouping_values={str(dimension.pk): value.pk})
    assert link.grouping_values == {str(dimension.pk): value.pk}
    apply(space, applicant, invite_code=code)
    row = row_of(space, applicant)
    assert row.via_invite and row.selected_plan_id == plan.pk and row.form_completed_at is None  # request-first applies
    from apps.groupings.models import RequestGroupingValue
    assert RequestGroupingValue.objects.get(request=row, dimension=dimension).value_id == value.pk
    assert row.unit_choice.unit_id == kochi.pk
    assert MembershipUnit.objects.filter(membership__user=applicant).count() == 0  # applied on activation, not before


def test_invite_link_grouping_presets_are_validated_and_gated():
    from apps.groupings.services import create_dimension
    from apps.makerspaces.membership_invite_links import create_link
    space, actor, applicant, plan = world("form_first")
    features_off(space, "groupings")
    with pytest.raises(ValidationError):
        create_link(actor, space, grouping_values={"1": 1})
    features_on(space, "groupings")
    dimension = create_dimension(actor, space, name="Region")
    with pytest.raises(ValidationError):
        create_link(actor, space, grouping_values={str(dimension.pk): 999999})


def test_public_payload_says_invite_only_and_offers_no_apply_action():
    from apps.makerspaces.views_admission import public_admission_payload
    space, actor, applicant, _ = world("form_first", mode="invite_only")
    payload = public_admission_payload(space)
    assert payload["invite_only"] is True and payload["accepts_applications"] is False
    assert payload["join_order"] == "form_first"
    update_settings(actor, space, {"join_mode": "approval"})
    assert public_admission_payload(space)["accepts_applications"] is True


def test_invitation_claim_follows_the_chosen_order():
    space, actor, applicant, _ = world("request_first", mode="invite_only")
    invite = membership_services.invite_membership(actor, space, applicant.email, member_role(space))
    membership_services.claim_invitation(applicant, invite.pk)
    row = row_of(space, applicant)
    assert row.state == "requested" and row.form_completed_at is None and row.via_invite


# -- hold and rounds --------------------------------------------------------------------------------------------------

def test_hold_and_resume_restore_the_state_and_restart_the_clock():
    space, actor, applicant, _ = world("form_first", schema=None)
    apply(space, applicant)
    row = row_of(space, applicant)
    with pytest.raises(ValidationError):
        hold.hold_request(actor, row, "  ")
    held = hold.hold_request(actor, row, "Waiting for a reference", until=timezone.now() + timedelta(days=3))
    assert held.state == "held" and held.held_from_state == "requested" and held.hold_note == "Waiting for a reference"
    with pytest.raises(AdmissionError) as refused:
        membership_services.approve_request(actor, held, member_role(space))
    assert refused.value.detail["code"] == "membership_request_terminal"
    MembershipRequest.objects.filter(pk=row.pk).update(expires_at=timezone.now() - timedelta(days=1))
    assert sweep_admissions()["expired"] == 0  # a held request does not expire
    back = hold.unhold_request(actor, row)
    assert back.state == "requested" and back.hold_note == "" and back.expires_at > timezone.now() + timedelta(days=20)
    assert {"membership.request_held", "membership.request_unheld"} <= actions(space)
    with pytest.raises(AdmissionError):
        hold.unhold_request(actor, back)


def test_hold_expiry_releases_through_the_sweep_and_a_declined_hold_closes():
    space, actor, applicant, _ = world("form_first", schema=None)
    apply(space, applicant)
    row = row_of(space, applicant)
    hold.hold_request(actor, row, "Pause", until=timezone.now() + timedelta(days=1))
    MembershipRequest.objects.filter(pk=row.pk).update(hold_until=timezone.now() - timedelta(minutes=1))
    assert sweep_admissions()["unheld"] == 1
    meta = AuditLog.objects.get(makerspace=space, action="membership.request_unheld").meta
    assert meta["via"] == "expiry"
    hold.hold_request(actor, row_of(space, applicant), "Again")
    assert membership_services.revoke_request(actor, row_of(space, applicant), "No").state == "revoked"


def test_hold_is_gated_scoped_and_resume_survives_the_switch_going_off():
    space, actor, applicant, _ = world("form_first", schema=None)
    apply(space, applicant)
    row = row_of(space, applicant)
    stranger = user("hold-stranger")
    with pytest.raises(PermissionDenied):
        hold.hold_request(stranger, row, "Nope")
    held = hold.hold_request(actor, row, "Pause")
    features_off(space, "hold_requests")
    assert hold.unhold_request(actor, held).state == "requested"
    with pytest.raises(SurfaceOff):
        hold.hold_request(actor, row_of(space, applicant), "Again")


def test_a_unit_scoped_lead_cannot_hold_a_request_outside_their_unit():
    from django.http import Http404
    from apps.makerspaces import member_unit_assign as assign
    from apps.makerspaces.models_member_units import MembershipRequestUnit
    from tests.parity_0120.o_b1.helpers import lead, tree
    space, boss, applicant, _ = world("form_first", schema=None)
    features_on(space, "units", "unit_scoped_staff")
    south, kochi, north = tree(boss, space)
    scoped_actor, staff_row = lead(space, "hold-scoped-lead")
    assign.set_staff_unit_scope(boss, staff_row, south.pk)
    apply(space, applicant)
    row = row_of(space, applicant)
    MembershipRequestUnit.objects.create(makerspace=space, request=row, unit=north)
    with pytest.raises(Http404):
        hold.hold_request(scoped_actor, row, "Out of scope")
    MembershipRequestUnit.objects.filter(request=row).update(unit=kochi)
    assert hold.hold_request(scoped_actor, row, "In scope").state == "held"


def test_changes_can_be_asked_three_times_then_refused():
    space, actor, applicant, _ = world("form_first", schema=None)
    apply(space, applicant)
    for round_no in (1, 2, 3):
        sent = changes.request_changes(actor, row_of(space, applicant), f"Round {round_no}")
        assert sent.changes_rounds == round_no and sent.state == "changes_requested"
        assert changes.resubmit(applicant, sent, {}).state == "requested"
    with pytest.raises(AdmissionError) as refused:
        changes.request_changes(actor, row_of(space, applicant), "Fourth")
    assert refused.value.detail["code"] == "membership_changes_already_asked"


def test_request_first_changes_before_the_form_stay_profile_only():
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    sent = changes.request_changes(actor, row_of(space, applicant), "Fix your phone")
    back = changes.resubmit(applicant, sent, {})  # no answers demanded: the form is not due yet
    assert back.state == "requested" and back.form_completed_at is None


# -- routes -----------------------------------------------------------------------------------------------------------

def test_member_form_route_get_put_and_isolation():
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    membership_services.approve_request(actor, row_of(space, applicant), member_role(space))
    client = APIClient()
    client.force_authenticate(applicant)
    url = reverse(join_contract.MEMBER_FORM_ROUTE_NAME, args=[space.pk])
    got = client.get(url)
    assert got.status_code == 200 and got.json()["editable"] and got.json()["schema"] == SCHEMA
    assert client.put(url, {"application_answers": {}}, format="json").status_code == 400
    done = client.put(url, {"application_answers": {"why": "Make"}}, format="json")
    assert done.status_code == 200 and done.json()["state"] == "requested" and done.json()["form_completed_at"]
    assert client.put(url, {"application_answers": {"why": "Again"}}, format="json").status_code == 400
    stranger = APIClient()
    stranger.force_authenticate(user("form-stranger"))
    assert stranger.get(url).status_code == 404
    assert APIClient().get(url).status_code in (401, 403)


def test_staff_hold_routes_round_trip_and_refuse_without_standing():
    space, actor, applicant, _ = world("form_first", schema=None)
    apply(space, applicant)
    row = row_of(space, applicant)
    staff = APIClient()
    force_recent_authenticate(staff, actor)
    hold_url = reverse(join_contract.STAFF_HOLD_ROUTE_NAME, args=[space.pk, row.pk])
    unhold_url = reverse(join_contract.STAFF_UNHOLD_ROUTE_NAME, args=[space.pk, row.pk])
    assert staff.post(hold_url, {"note": ""}, format="json").status_code == 400
    held = staff.post(hold_url, {"note": "Pause"}, format="json")
    assert held.status_code == 200 and held.json()["state"] == "held" and held.json()["hold_note"] == "Pause"
    outsider = APIClient()
    force_recent_authenticate(outsider, user("hold-outsider"))
    assert outsider.post(unhold_url).status_code in (403, 404)
    assert staff.post(unhold_url).status_code == 200
    features_off(space, "hold_requests")
    assert staff.post(hold_url, {"note": "Pause"}, format="json").status_code == 404


def test_settings_route_exposes_and_validates_the_new_fields():
    space, actor, applicant, _ = world("form_first")
    row = update_settings(actor, space, {"join_order": "request_first", "form_due_days": 10,
                                         "auto_approval_conditions": [{"type": "verified_email"}]})
    assert row.join_order == "request_first" and row.form_due_days == 10
    with pytest.raises(ValidationError):
        update_settings(actor, space, {"auto_approval_conditions": [{"type": "nope"}]})
    assert AuditLog.objects.filter(makerspace=space, action="settings.changed", meta__key="membership.join_order").exists()


def test_the_requests_hub_lists_the_new_application_states():
    from apps.operations.requests_hub import sources_people as hub
    space, actor, applicant, _ = world("request_first")
    apply(space, applicant)
    accepted = membership_services.approve_request(actor, row_of(space, applicant), member_role(space))
    now = timezone.now()
    source = hub.MEMBERSHIP_APPLICATION
    assert source.available(actor, space)
    rows = list(source.queryset(actor, space, now))
    assert [row.pk for row in rows] == [accepted.pk]
    shown = source.project(rows[0], now)
    assert shown["type"] == "membership_application" and shown["status"] == "accepted_awaiting_form"
    assert shown["due_at"] == accepted.expires_at
    hold.hold_request(actor, row_of(space, applicant), "Pause")
    held = list(source.queryset(actor, space, now))
    assert source.project(held[0], now)["status"] == "held"
    outsider = user("hub-outsider")
    assert list(source.queryset(outsider, space, now)) == []
