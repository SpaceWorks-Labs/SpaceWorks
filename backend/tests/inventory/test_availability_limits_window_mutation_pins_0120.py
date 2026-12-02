"""Mutation pins (decision 457, MUT-A): borrow limits, the time-window projection and the stock projections."""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.inventory import availability
from apps.inventory import availability_projections as projections
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.models import MembershipPlan, MembershipTerm
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.return_helpers import make_product, make_space, make_user

pytestmark = pytest.mark.django_db


def refused_code(space, member, incoming, **kwargs):
    with pytest.raises(ValidationError) as caught:
        availability.enforce_borrow_limits(space, member, incoming, **kwargs)
    return str(caught.value.detail["code"]), str(caught.value.detail["detail"])


# ---- borrow limits ---------------------------------------------------------------------------------------


def test_the_active_loan_limit_refuses_at_the_ceiling_and_not_below_it():
    space, member, _, _, _, policy, _ = setup_loan("alw-active")
    policy.loan_max_active = 2
    policy.save()
    availability.enforce_borrow_limits(space, member, 1)  # one active loan of two
    second = HardwareRequest.objects.create(makerspace=space, requester=member, requester_username=member.username,
                                            status="partially_returned")
    assert refused_code(space, member, 1) == ("loan_limit", "The borrower has reached the active-loan limit.")
    second.status = "returned"
    second.save(update_fields=["status"])
    availability.enforce_borrow_limits(space, member, 1)


def test_a_zero_cap_means_no_cap_and_the_item_limit_counts_outstanding_plus_incoming():
    space, member, _, _, request, policy, _ = setup_loan("alw-items")
    policy.loan_max_active, policy.loan_max_items = 0, 5
    policy.save()
    item = request.items.get()
    item.issued_quantity, item.returned_quantity, item.damaged_quantity, item.missing_quantity = 6, 1, 1, 1
    item.save()  # 3 still out
    availability.enforce_borrow_limits(space, member, 2)  # 3 + 2 == 5: allowed
    assert refused_code(space, member, 3) == ("item_limit", "This handover exceeds the borrower item limit.")
    policy.loan_max_items = 0
    policy.save()
    availability.enforce_borrow_limits(space, member, 500)


def test_the_limits_are_ignored_while_the_switch_is_off():
    space, member, _, _, _, policy, _ = setup_loan("alw-off")
    policy.loan_max_active, policy.loan_max_items = 1, 1
    policy.save()
    space.enabled_features = [name for name in space.enabled_features if name != "loans.limits"]
    space.save(update_fields=["enabled_features"])
    assert availability.enforce_borrow_limits(space, member, 50) is None
    assert availability.borrower_allowance(space, member) is None


def test_the_contact_key_narrows_the_count_to_one_account_less_borrower():
    space, member, _, _, _, policy, _ = setup_loan("alw-key")
    policy.loan_max_active = 1
    policy.save()
    mine = HardwareRequest.objects.get(requester=member)
    mine.anonymous_payload_fingerprint = "abc"
    mine.save(update_fields=["anonymous_payload_fingerprint"])
    assert refused_code(space, member, 1, contact_key="abc")[0] == "loan_limit"
    availability.enforce_borrow_limits(space, member, 1, contact_key="someone-else")  # that person has no loan
    assert refused_code(space, member, 1)[0] == "loan_limit"  # no key: every loan of the principal counts


def test_a_plan_overrides_each_cap_only_when_it_sets_one():
    space, member, membership, _, request, policy, _ = setup_loan("alw-plan")
    policy.loan_max_active, policy.loan_max_items = 1, 1
    policy.save()
    now = timezone.now()
    plan = MembershipPlan.objects.create(makerspace=space, name="Items only", interval="monthly",
                                         loan_max_active=None, loan_max_items=9)
    MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now - timedelta(days=1),
                                  ends_at=now + timedelta(days=30))
    # loan_max_active stays the space's 1; loan_max_items becomes the plan's 9.
    assert refused_code(space, member, 1)[0] == "loan_limit"
    assert availability.borrower_allowance(space, member)["items_out"]["limit"] == 9
    assert availability.borrower_allowance(space, member)["active_loans"]["limit"] == 1
    HardwareRequest.objects.filter(pk=request.pk).update(status="returned")
    availability.enforce_borrow_limits(space, member, 9)
    assert refused_code(space, member, 10)[0] == "item_limit"


def test_only_the_current_term_with_the_latest_end_counts_toward_a_plan_cap():
    space, member, membership, _, _, policy, _ = setup_loan("alw-terms")
    policy.loan_max_active = 5
    policy.save()
    now = timezone.now()
    wide = MembershipPlan.objects.create(makerspace=space, name="Wide", interval="monthly", loan_max_active=7)
    narrow = MembershipPlan.objects.create(makerspace=space, name="Narrow", interval="monthly", loan_max_active=3)
    for plan, start, end in ((wide, -10, 5), (narrow, -5, 20),  # both current: the later end wins
                             (wide, -40, -20), (wide, 3, 30)):  # one lapsed, one not yet started
        MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now + timedelta(days=start),
                                      ends_at=now + timedelta(days=end))
    assert availability.borrower_allowance(space, member)["active_loans"]["limit"] == 3


def test_the_allowance_card_reports_what_is_in_use_and_none_for_an_unlimited_cap():
    space, member, _, _, request, policy, _ = setup_loan("alw-card")
    other = make_user("alw-card-other")
    HardwareRequest.objects.create(makerspace=space, requester=other, requester_username=other.username,
                                   status="issued")
    HardwareRequest.objects.create(makerspace=space, requester=member, requester_username=member.username,
                                   status="pending_approval")
    item = request.items.get()
    item.issued_quantity, item.returned_quantity, item.damaged_quantity, item.missing_quantity = 5, 1, 1, 1
    item.save()
    assert availability.borrower_allowance(space, member) == {
        "active_loans": {"used": 1, "limit": None}, "items_out": {"used": 2, "limit": None}}
    policy.loan_max_active, policy.loan_max_items = 4, 6
    policy.save()
    assert availability.borrower_allowance(space, member) == {
        "active_loans": {"used": 1, "limit": 4}, "items_out": {"used": 2, "limit": 6}}


def test_the_request_product_and_submission_wrappers_total_their_quantities():
    space, member, _, product, request, _, _ = setup_loan("alw-wrappers")
    item = request.items.get()
    item.accepted_quantity = 4
    item.save()
    second = HardwareRequestItem.objects.create(request=request, product=product, requested_quantity=2,
                                                accepted_quantity=2)
    request.anonymous_payload_fingerprint = "fp"
    with patch("apps.inventory.availability_loan_limits.enforce_borrow_limits") as enforce:
        availability.enforce_request_borrow_limits(request, {second.pk: (1, "remove")})
        availability.enforce_product_borrow_limits(space, member, {1: 2, 2: 3}, contact_key="k")
        availability.enforce_submission_borrow_limits(space, member, [{"quantity": 2}, {"quantity": 4}])
    calls = enforce.call_args_list
    assert calls[0].args == (space, member, 5) and calls[0].kwargs == {"contact_key": "fp"}  # 4 + (2 - 1)
    assert calls[1].args == (space, member, 5) and calls[1].kwargs == {"contact_key": "k"}
    assert calls[2].args == (space, member, 6) and calls[2].kwargs == {"contact_key": ""}


def test_outstanding_request_items_keeps_only_items_with_units_still_out():
    space, member, _, product, request, _, _ = setup_loan("alw-outstanding")
    item = request.items.get()
    item.issued_quantity, item.returned_quantity, item.damaged_quantity, item.missing_quantity = 3, 1, 1, 1
    item.save()  # 3 issued, 3 accounted for: nothing out
    open_item = HardwareRequestItem.objects.create(request=request, product=product, requested_quantity=3,
                                                   accepted_quantity=3, issued_quantity=3, returned_quantity=1)
    kept = availability.outstanding_request_items(HardwareRequestItem.objects.filter(request=request))
    assert list(kept.values_list("pk", flat=True)) == [open_item.pk]


# ---- the time-window projection ----------------------------------------------------------------------------

NOW = datetime(2026, 11, 1, 12, 0, tzinfo=dt_timezone.utc)
STARTS, ENDS = NOW + timedelta(days=2), NOW + timedelta(days=3)


def out_loan(space, product, due, issued, returned=0, damaged=0, missing=0, status="issued"):
    requester = make_user(f"alw-win-{HardwareRequest.objects.count()}")
    request = HardwareRequest.objects.create(makerspace=space, requester=requester, requester_username=requester.username,
                                             status=status, return_due_at=due)
    HardwareRequestItem.objects.create(request=request, product=product, requested_quantity=issued,
                                       accepted_quantity=issued, issued_quantity=issued, returned_quantity=returned,
                                       damaged_quantity=damaged, missing_quantity=missing)


def test_the_window_counts_units_due_back_between_now_and_the_start_inclusive():
    space = make_space("alw-window")
    product = make_product(space, total_quantity=20, available_quantity=2, reserved_quantity=1, issued_quantity=5)
    out_loan(space, product, NOW, 2)                                              # due exactly now: counts
    out_loan(space, product, STARTS, 2, returned=1)                               # due exactly at the start: counts
    out_loan(space, product, NOW - timedelta(seconds=1), 9)                       # already overdue: not counted on
    out_loan(space, product, STARTS + timedelta(seconds=1), 9)                    # back too late
    out_loan(space, product, NOW + timedelta(days=1), 9, status="accepted")       # not out yet
    out_loan(space, product, NOW + timedelta(days=1), 4, returned=1, damaged=1, missing=1, status="partially_returned")
    result = availability.window_availability([product], STARTS, ENDS, now=NOW)
    assert result == {product.pk: {"free": 6, "committed": 2, "back_before_window": 4, "lendable": 8}}


def test_units_back_before_the_window_are_capped_by_the_issued_bucket_and_never_negative():
    space = make_space("alw-window-cap")
    capped = make_product(space, "Capped", total_quantity=20, available_quantity=1, issued_quantity=1)
    drifted = make_product(space, "Drifted", total_quantity=20, available_quantity=1, issued_quantity=2)
    out_loan(space, capped, NOW + timedelta(days=1), 3)
    out_loan(space, drifted, NOW + timedelta(days=1), 1, returned=3)  # a drifted row: -2 out
    result = availability.window_availability([capped, drifted], STARTS, ENDS, now=NOW)
    assert result[capped.pk] == {"free": 2, "committed": 0, "back_before_window": 1, "lendable": 2}
    assert result[drifted.pk] == {"free": 1, "committed": 2, "back_before_window": 0, "lendable": 3}


def test_a_window_that_has_already_started_expects_nothing_back():
    space = make_space("alw-window-started")
    product = make_product(space, total_quantity=20, available_quantity=2, issued_quantity=3)
    out_loan(space, product, NOW, 3)
    for starts in (NOW, NOW - timedelta(hours=1)):
        result = availability.window_availability([product], starts, ENDS, now=NOW)
        assert result[product.pk] == {"free": 2, "committed": 3, "back_before_window": 0, "lendable": 5}


def test_the_window_defaults_to_the_current_time_and_validates_its_bounds():
    space = make_space("alw-window-args")
    product = make_product(space, total_quantity=20, available_quantity=2, issued_quantity=3)
    out_loan(space, product, timezone.now() + timedelta(hours=1), 3)
    soon = timezone.now() + timedelta(days=2)
    result = availability.window_availability([product], soon, soon + timedelta(days=1))
    assert result[product.pk]["back_before_window"] == 3
    assert availability.window_availability([], None, None) == {}
    same = availability.window_availability([product], STARTS, STARTS, now=NOW)  # a zero-length window is fine
    assert same[product.pk]["lendable"] == 5
    for starts, ends in ((None, ENDS), (STARTS, None), (ENDS, STARTS)):
        with pytest.raises(ValueError, match="A window needs a start at or before its end."):
            availability.window_availability([product], starts, ends, now=NOW)


# ---- projections --------------------------------------------------------------------------------------------


def item(**counts):
    base = dict(issued_quantity=0, returned_quantity=0, damaged_quantity=0, missing_quantity=0, accepted_quantity=0)
    return SimpleNamespace(**{**base, **counts})


def test_outstanding_and_reserved_units_follow_the_item_counters_and_status():
    assert projections.item_outstanding(item(issued_quantity=5, returned_quantity=1, damaged_quantity=1,
                                             missing_quantity=1)) == 2
    assert projections.item_outstanding(item(issued_quantity=1, returned_quantity=3)) == 0
    assert projections.item_reserved(item(accepted_quantity=5, issued_quantity=2), "accepted") == 3
    assert projections.item_reserved(item(accepted_quantity=2, issued_quantity=5), "accepted") == 0
    assert projections.item_reserved(item(accepted_quantity=5), "issued") == 0
    request = SimpleNamespace(status="accepted", items=SimpleNamespace(all=lambda: [
        item(accepted_quantity=3), item(accepted_quantity=2, issued_quantity=1)]))
    assert projections.reserved_units(request) == 4
    assert projections.outstanding_units(SimpleNamespace(items=SimpleNamespace(all=lambda: [
        item(issued_quantity=3, returned_quantity=1), item(issued_quantity=2)]))) == 4


def _warned(rows):
    return [(product.pk, code, count) for product, code, count in rows]


def test_stock_warnings_cover_repair_reserved_but_missing_and_short_asks_in_product_order():
    space = make_space("alw-warn")
    plain = make_product(space, "Plain", total_quantity=20, available_quantity=2, needs_fix_quantity=3,
                         reserved_quantity=4)
    individual = make_product(space, "Ind", tracking_mode="individual", total_quantity=20, available_quantity=5,
                              reserved_quantity=4)
    for n, status in enumerate(("available", "available", "maintenance", "maintenance", "maintenance", "issued")):
        InventoryAsset.objects.create(makerspace=space, product=individual, asset_tag=f"w{n}", status=status)
    warnings = projections.stock_warnings({individual.pk: individual, plain.pk: plain},
                                          {plain.pk: 3, individual.pk: 2})
    assert _warned(warnings) == [
        (plain.pk, "units_under_repair", 3),
        (plain.pk, "insufficient_stock", 3),               # 3 asked, 2 available
        (individual.pk, "units_under_repair", 3),           # three assets in maintenance
        (individual.pk, "reserved_units_unavailable", 2),   # 4 reserved, 2 on the shelf
        (individual.pk, "insufficient_stock", 2),           # the assets cannot cover 2 + 4 reserved
    ]


def test_stock_warnings_stay_quiet_when_stock_covers_the_ask_exactly():
    space = make_space("alw-quiet")
    plain = make_product(space, "Plain", total_quantity=20, available_quantity=3, reserved_quantity=5)
    individual = make_product(space, "Ind", tracking_mode="individual", total_quantity=20, available_quantity=5,
                              reserved_quantity=2)
    for n in range(4):
        InventoryAsset.objects.create(makerspace=space, product=individual, asset_tag=f"q{n}", status="available")
    assert projections.stock_warnings({plain.pk: plain, individual.pk: individual},
                                      {plain.pk: 3, individual.pk: 2, 99: 0}) == []
    assert projections.stock_warnings({}, {}) == []


def test_request_stock_warnings_check_held_products_and_sum_only_the_asks_awaiting_review():
    space = make_space("alw-request-warn")
    held_product = make_product(space, "Held", total_quantity=20, available_quantity=1, needs_fix_quantity=2)
    asked = make_product(space, "Asked", total_quantity=20, available_quantity=3)
    held = HardwareRequest.objects.create(makerspace=space, requester=make_user("alw-rw-a"),
                                          requester_username="alw-rw-a", status="accepted")
    HardwareRequestItem.objects.create(request=held, product=held_product, requested_quantity=9, accepted_quantity=9)
    asking = []
    for name, quantity in (("alw-rw-b", 2), ("alw-rw-c", 2)):
        request = HardwareRequest.objects.create(makerspace=space, requester=make_user(name), requester_username=name,
                                                 status="pending_approval")
        HardwareRequestItem.objects.create(request=request, product=asked, requested_quantity=quantity)
        asking.append(request)
    warnings = projections.request_stock_warnings([held], asking)
    assert sorted(_warned(warnings)) == sorted([(held_product.pk, "units_under_repair", 2),
                                                (asked.pk, "insufficient_stock", 4)])
    assert projections.request_stock_warnings([], []) == []
