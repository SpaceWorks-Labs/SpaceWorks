"""DEEP-UX-5: the staff Requests hub -- per-role types, module gates, tenancy, pagination, filters, masking."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.operations.requests_hub import SOURCES, available_sources
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_product, make_space, make_user

pytestmark = pytest.mark.django_db

MODULES = ("machines", "machine_service", "events", "bookings", "request_workflow", "staff_admin", "membership",
           "stocktake", "event_reimbursements", "shop")
FEATURES = ("loans.enabled", "membership.erasure", "membership.volunteer_credit", "billing.offline_claims",
            "machines.repairs", "inventory.repairs", "bookings.room_repairs")


def _space(slug, modules=MODULES, features=FEATURES):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | set(modules))
    space.enabled_features = sorted(set(space.enabled_features or []) | set(features))
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return space


def _url(space, **query):
    from urllib.parse import urlencode
    return reverse("operations-requests-hub", args=[space.pk]) + (f"?{urlencode(query)}" if query else "")


def _pending_request(space, product, *, status=HardwareRequest.Status.PENDING_APPROVAL, requester=None, **fields):
    requester = requester or make_user(f"hub-req-{space.slug}-{HardwareRequest.objects.count()}")
    row = HardwareRequest.objects.create(makerspace=space, requester=requester, requester_username=requester.username,
                                         status=status, **fields)
    HardwareRequestItem.objects.create(request=row, product=product, requested_quantity=1)
    return row


def _pending_booking(space, room):
    start = timezone.now() + timedelta(days=2)
    return Booking.objects.create(space=room, name="Ada", email="ada@example.test", starts_at=start,
                                  ends_at=start + timedelta(hours=1), status=Booking.Status.PENDING)


def _types(client, space):
    response = client.get(_url(space))
    assert response.status_code == 200, response.data
    return {row["key"]: row for row in response.json()["types"]}, response.json()


def test_space_manager_sees_every_type_and_no_source_fails():
    space = _space("dux5-all")
    sm = staff_account(space, "dux5-all-sm", "space_manager")
    _pending_request(space, make_product(space))
    _pending_booking(space, BookableSpace.objects.create(makerspace=space, name="Hall"))
    types, body = _types(authenticated_client(sm), space)
    assert body["errors"] == []
    assert {"loan_request", "loan_handout", "loan_return", "membership_application",
            "volunteer_hours", "event_registration", "booking", "machine_job", "repair", "stocktake",
            "refund_case", "paid_claim", "settlement_confirmation", "event_payout", "card_design", "shop_order"} <= set(types)
    assert types["loan_request"]["pending"] == 1 and types["booking"]["pending"] == 1
    assert body["total"] == sum(row["pending"] for row in types.values()) >= 2
    assert {row["type"] for row in body["results"]} == {"loan_request", "booking"}


def test_each_role_sees_only_the_types_its_actions_cover():
    space = _space("dux5-roles")
    keys = lambda slug: {s.key for s in available_sources(staff_account(space, f"dux5-{slug}", slug), space)}  # noqa: E731
    inventory, booking, handover = keys("inventory_manager"), keys("booking_manager"), keys("handover")
    events, technician, shop = keys("event_manager"), keys("technician"), keys("shop_manager")
    assert {"loan_request", "loan_handout", "loan_return"} <= inventory and "booking" not in inventory
    assert "booking" in booking and not booking & {"loan_request", "membership_application", "machine_job"}
    assert {"loan_handout", "loan_return"} <= handover and "loan_request" not in handover  # issue/return, never decide
    assert "event_registration" in events and "booking" not in events and "refund_case" in events
    assert technician <= {"repair", "work_order"}  # COMP-1 added technician work orders to the hub
    assert "shop_order" in shop and not shop & {"loan_request", "booking", "membership_application", "event_registration"}


def test_a_member_and_a_foreign_space_manager_get_404():
    space, other = _space("dux5-home"), _space("dux5-away")
    member = staff_account(space, "dux5-member", "member")
    foreign = staff_account(other, "dux5-foreign", "space_manager")
    assert authenticated_client(member).get(_url(space)).status_code == 404
    assert authenticated_client(foreign).get(_url(space)).status_code == 404


def test_rows_never_cross_tenants():
    space, other = _space("dux5-a"), _space("dux5-b")
    sm = staff_account(space, "dux5-a-sm", "space_manager")
    mine = _pending_request(space, make_product(space))
    _pending_request(other, make_product(other))
    body = authenticated_client(sm).get(_url(space)).json()
    assert [row["id"] for row in body["results"] if row["type"] == "loan_request"] == [str(mine.pk)]
    assert body["count"] == 1


def test_a_switched_off_module_hides_its_type():
    space = _space("dux5-off", modules=tuple(m for m in MODULES if m != "bookings"), features=())
    space.enabled_modules = [key for key in space.enabled_modules if key != "bookings"]  # a new space may default it on
    space.enabled_features = [key for key in space.enabled_features or [] if key != "loans.enabled"]
    space.save(update_fields=["enabled_modules", "enabled_features"])
    sm = staff_account(space, "dux5-off-sm", "space_manager")
    keys = {source.key for source in available_sources(sm, space)}
    assert "booking" not in keys
    assert not keys & {"loan_request", "loan_handout", "loan_return", "stocktake"}  # loans.enabled is off
    assert "volunteer_hours" not in keys and "membership_application" in keys  # module on, capability off


def test_pagination_is_24_oldest_first_with_next_and_previous():
    space = _space("dux5-pages")
    sm = staff_account(space, "dux5-pages-sm", "space_manager")
    product = make_product(space)
    rows = [_pending_request(space, product) for _ in range(30)]
    client = authenticated_client(sm)
    first = client.get(_url(space, type="loan_request")).json()
    assert first["count"] == 30 and len(first["results"]) == 24 and first["previous"] is None and first["next"]
    assert [row["id"] for row in first["results"]] == [str(row.pk) for row in rows[:24]]
    second = client.get(_url(space, type="loan_request", page=2)).json()
    assert [row["id"] for row in second["results"]] == [str(row.pk) for row in rows[24:]] and second["next"] is None
    newest = client.get(_url(space, type="loan_request", ordering="-created_at")).json()
    assert newest["results"][0]["id"] == str(rows[-1].pk)
    counts = client.get(_url(space, view="counts")).json()
    assert counts["results"] == [] and counts["total"] >= 30


def test_filters_overdue_requester_search_and_quick_actions():
    space = _space("dux5-filters")
    inventory = staff_account(space, "dux5-f-inv", "inventory_manager")
    handover = staff_account(space, "dux5-f-hand", "handover")
    product = make_product(space, name="Soldering station")
    asker = make_user("dux5-asker", display_name="Grace Hopper")
    pending = _pending_request(space, product, requester=asker)
    late = _pending_request(space, product, status=HardwareRequest.Status.ISSUED,
                            return_due_at=timezone.now() - timedelta(days=1))
    client = authenticated_client(inventory)
    overdue = client.get(_url(space, overdue="true")).json()["results"]
    assert [(row["type"], row["id"], row["overdue"]) for row in overdue] == [("loan_return", str(late.pk), True)]
    assert [row["id"] for row in client.get(_url(space, requester=asker.pk)).json()["results"]] == [str(pending.pk)]
    assert [row["id"] for row in client.get(_url(space, q="grace")).json()["results"]] == [str(pending.pk)]
    assert client.get(_url(space, q="nothing-like-this")).json()["count"] == 0
    row = next(r for r in client.get(_url(space, type="loan_request")).json()["results"])
    assert row["quick_actions"] == ["accept", "reject"] and row["link"]["tab"] == "requests"
    assert client.get(_url(space, assigned="me")).json()["count"] == 0  # loans have no assignee
    desk = authenticated_client(handover).get(_url(space)).json()
    assert "loan_request" not in {t["key"] for t in desk["types"]}
    assert all(row["quick_actions"] == [] for row in desk["results"])


def test_superadmin_without_a_pii_window_sees_masked_names_and_cannot_search_them():
    from apps.accounts.models import User
    from apps.accounts.pii_presentation import MASK

    space = _space("dux5-mask")
    admin = User.objects.create_superuser("dux5-root", "root@example.test", None)
    _pending_request(space, make_product(space), requester=make_user("dux5-masked", display_name="Ada Lovelace"))
    client = authenticated_client(admin)
    body = client.get(_url(space, type="loan_request")).json()
    assert body["results"][0]["requester"]["name"] == MASK
    assert client.get(_url(space, type="loan_request", q="lovelace")).json()["count"] == 1  # name search ignored


def test_every_type_key_is_unique_and_documented():
    keys = [source.key for source in SOURCES]
    assert len(keys) == len(set(keys))
    from apps.operations.views_requests_hub import TYPE_KEYS
    assert TYPE_KEYS == keys


def test_card_designs_waiting_for_approval_are_a_hub_type_for_the_approver_only():
    """Decision 945: card-design approvals had no queue; the hub lists them for APPROVE_CARD_DESIGNS holders."""
    from apps.card_designs.models import CardDesign, CardDesignApproval

    space = _space("dux5-cards")
    sm = staff_account(space, "dux5-cards-sm", "space_manager")
    booking = staff_account(space, "dux5-cards-bk", "booking_manager")
    design = CardDesign.objects.create(makerspace=space, domain="member_cards", name="Gold card", document={},
                                       status=CardDesign.Status.PENDING_APPROVAL)
    CardDesignApproval.objects.create(design=design, revision=design.revision, requested_by=booking)
    body = authenticated_client(sm).get(_url(space, type="card_design")).json()
    assert [(row["id"], row["title"], row["requester"]["id"]) for row in body["results"]] == [
        (str(design.pk), "Gold card", booking.pk)]
    assert body["results"][0]["link"] == {"tab": "cards", "filters": {"cardsTab": "design"}}
    assert "card_design" not in {source.key for source in available_sources(booking, space)}
    CardDesign.objects.filter(pk=design.pk).update(status=CardDesign.Status.DRAFT)
    assert authenticated_client(sm).get(_url(space, type="card_design")).json()["count"] == 0
