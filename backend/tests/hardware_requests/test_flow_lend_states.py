"""FLOW-LEND (decision 1139): every request/loan route x every real HardwareRequest status, over HTTP.

The service-level census (test_state_census_cx9_wp1r3b) proves the workflow functions; this file proves the ROUTES
a person or a handover desk actually calls refuse the wrong states with a typed error and write nothing.
"""
import pytest
from django.urls import reverse

from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.inventory.models import InventoryProduct
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.hardware_requests.test_command_roles_cx9_wp1r3b import COMMANDS, payload
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.hardware_requests.test_state_census_cx9_wp1r3b import prepare
from tests.operations.route_support_cx11b_g4 import send, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow, pytest.mark.area_lending]

# Which statuses each staff command may act on (the workflow state machine, restated independently).
ALLOWED = {
    "request-accept": {"pending_approval"},
    "request-reject": {"pending_approval"},
    "request-assign-box": {"accepted"},
    "request-issue": {"accepted"},
    "request-return-due": {"accepted", "issued", "partially_returned"},
    "request-return": {"issued", "partially_returned"},
    "guest-admin-request-return": {"issued", "partially_returned"},
    "request-declare-lost": {"issued", "partially_returned"},  # decision 2129
    "staff-request-cancel": {"pending_approval", "accepted"},
    "staff-loan-renew": {"issued", "partially_returned"},
}
DESTINATION = {"request-accept": "accepted", "request-reject": "rejected", "request-issue": "issued",
               "request-return": "returned", "guest-admin-request-return": "returned",
               "staff-request-cancel": "cancelled", "request-declare-lost": "closed_with_issue"}


def test_every_staff_command_has_an_allowed_set():
    assert set(COMMANDS) == set(ALLOWED)


@pytest.mark.parametrize("state", HardwareRequest.Status.values)
@pytest.mark.parametrize("name", COMMANDS)
def test_a_staff_route_acts_only_in_its_allowed_statuses_and_refuses_the_rest_without_writing(name, state, monkeypatch):
    space, _, _, row, issue, returned, now = prepare(False, state, monkeypatch)
    actor = staff_account(space, "flend-state-actor", "space_manager")
    client = role_client(actor, space, False)
    args = [space.pk, row.pk] if name in {"staff-request-cancel", "staff-loan-renew"} else [row.pk]
    before = snapshot()
    response = send(client, "POST", reverse("hardware_requests:" + name, args=args), payload(name, row, issue, returned, now))
    row.refresh_from_db()
    if state in ALLOWED[name]:
        assert response.status_code == 200, response.content
        assert row.status == DESTINATION.get(name, state)
        return
    # Exact refusal per route (1133/1145): the state guard answers before any payload validation.
    expected = (400, "loan_not_active") if name == "staff-loan-renew" else (409, "invalid_transition")
    assert (response.status_code, response.json().get("code")) == expected, response.content
    assert row.status == state
    assert snapshot() == before


def _loan_in(slug, state):
    space, member, _, product, request, policy, client = setup_loan(slug)
    accepted = state == "accepted"
    HardwareRequest.objects.filter(pk=request.pk).update(status=state)
    HardwareRequestItem.objects.filter(request=request).update(issued_quantity=0 if accepted or state not in {"issued", "partially_returned"} else 1)
    InventoryProduct.objects.filter(pk=product.pk).update(
        available_quantity=9 if accepted or state in {"issued", "partially_returned"} else 10,
        reserved_quantity=1 if accepted else 0, issued_quantity=1 if state in {"issued", "partially_returned"} else 0)
    return space, request, client


@pytest.mark.parametrize("state", HardwareRequest.Status.values)
def test_member_renew_route_acts_only_on_a_live_loan(state):
    space, request, client = _loan_in(f"flend-renew-{state}", state)
    before = HardwareRequest.objects.get(pk=request.pk)
    response = client.post(f"/api/v1/member/makerspaces/{space.pk}/loans/{request.pk}/renew", {}, format="json")
    after = HardwareRequest.objects.get(pk=request.pk)
    if state in {"issued", "partially_returned"}:
        assert response.status_code == 200, response.content
        assert after.renewal_count == before.renewal_count + 1
        return
    assert (response.status_code, response.json()["code"]) == (400, "loan_not_active"), response.content
    assert (after.status, after.renewal_count, after.return_due_at) == (state, before.renewal_count, before.return_due_at)


@pytest.mark.parametrize("state", HardwareRequest.Status.values)
def test_member_withdraw_route_acts_only_on_a_pending_or_accepted_request(state):
    space, request, client = _loan_in(f"flend-withdraw-{state}", state)
    space.enabled_features = sorted(set(space.enabled_features) | {"loans.withdrawals"})
    space.save(update_fields=["enabled_features"])
    response = client.post(f"/api/v1/member/makerspaces/{space.pk}/requests/{request.pk}/withdraw", {}, format="json")
    request.refresh_from_db()
    if state in {"pending_approval", "accepted"}:
        assert response.status_code == 200, response.content
        assert request.status == "cancelled"
        product = InventoryProduct.objects.get(makerspace=space)
        assert (product.available_quantity, product.reserved_quantity) == (10, 0)  # the hold is released
        return
    assert (response.status_code, response.json()["code"]) == (409, "invalid_transition"), response.content
    assert request.status == state


@pytest.mark.parametrize("state", ["waiting", "offered", "claimed", "fulfilled", "lapsed", "cancelled"])
def test_leaving_a_waitlist_acts_only_on_a_waiting_or_offered_entry_and_releases_its_hold(state):
    from django.db import transaction

    from apps.hardware_requests.models import LoanWaitlistEntry
    from apps.inventory import availability
    from tests.hardware_requests.test_new_states import space_with
    from tests.return_helpers import authenticated_client, make_product, make_user

    space = space_with(f"flend-wl-{state}", "loans.waitlist")
    product = make_product(space, total_quantity=2, available_quantity=2)
    user = make_user(f"flend-wl-user-{state}", access_status="active")
    held = 1 if state == "offered" else 0
    if held:
        with transaction.atomic():
            availability.hold_for_waitlist(product.pk, held)
    entry = LoanWaitlistEntry.objects.create(makerspace=space, product=product, user=user, quantity=1,
                                             status=state, held_quantity=held)
    response = authenticated_client(user).post(
        f"/api/v1/member/makerspaces/{space.pk}/waitlist/{entry.pk}/leave", {}, format="json")
    entry.refresh_from_db()
    product.refresh_from_db()
    if state in {"waiting", "offered"}:
        assert response.status_code == 200, response.content
        assert entry.status == "cancelled"
        assert (product.available_quantity, product.reserved_quantity) == (2, 0)  # an offer's held unit is freed
        return
    assert response.status_code == 400 and "cannot be left" in str(response.json()), response.content
    assert entry.status == state


# product state -> (fields set after the world is built, self-checkout allowed?)
SELF_CHECKOUT = {
    "in_stock": ({}, True),
    "reserved": (dict(total_quantity=10, available_quantity=9, reserved_quantity=1), True),
    "issued": (dict(available_quantity=8, issued_quantity=2), True),
    "damaged": (dict(available_quantity=9, damaged_quantity=1), True),
    "lost": (dict(available_quantity=9, lost_quantity=1), True),
    "needs_fix": (dict(available_quantity=9, needs_fix_quantity=1), True),
    "archived": (dict(is_archived=True), False),
    "consumable": (dict(is_consumable=True), False),
    "hidden_from_public": (dict(is_public=False), False),
    "individual_no_units": (dict(tracking_mode="individual", total_quantity=0, available_quantity=0), False),
    "all_stock_reserved": (dict(total_quantity=10, available_quantity=0, reserved_quantity=10), False),
}


@pytest.mark.parametrize("state", list(SELF_CHECKOUT))
def test_public_tool_checkout_lends_only_available_stock_of_an_enabled_lendable_item(state, monkeypatch):
    from apps.boxes.models import QrCode
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world as world

    space, client, actor, product, issue, _ = world(False, monkeypatch)
    fields, allowed = SELF_CHECKOUT[state]
    type(product).objects.filter(pk=product.pk).update(**fields)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    before = type(product).objects.get(pk=product.pk)
    body = {"payload": qr.payload, "evidence_id": issue.pk, "remark": "All parts present"}
    response = send(client, "POST", reverse("hardware_requests:public-tool-checkout", kwargs={"makerspace_slug": space.slug}), body)
    after = type(product).objects.get(pk=product.pk)
    issue.refresh_from_db()
    if allowed:
        assert response.status_code == 201, response.content
        assert (after.available_quantity, after.issued_quantity) == (before.available_quantity - 1, before.issued_quantity + 1)
        assert issue.consumption_state == "consumed"
        return
    code = {
        "archived": "tool_not_eligible", "consumable": "consumable_not_loanable",
        "hidden_from_public": "tool_not_eligible", "individual_no_units": "asset_qr_required",
        "all_stock_reserved": "tool_unavailable",
    }[state]
    assert (response.status_code, response.json()["code"]) == (400, code), response.content
    assert (after.available_quantity, after.issued_quantity, after.reserved_quantity) == (
        before.available_quantity, before.issued_quantity, before.reserved_quantity)
    assert issue.consumption_state != "consumed"
