"""FIX-955 (REVIEW-DEEPUX minors 2-5): ASCII-only ids in queue filters, the email-search oracle, guest-pass sponsors."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import User
from tests.audit_explorer_helpers import custom_role_member
from tests.fixed_roles.helpers import staff_account
from tests.payments.recon_f_helpers import pending_charge
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db
SUP = "\u00b2"  # str.isdigit() is True, int() raises ValueError


# --- finding 2: unicode digits are never a 500 ------------------------------------------------------------------

def test_shop_orders_ignore_unicode_digit_filters():
    from tests.shop.helpers import client, shop_manager, shop_space
    space = shop_space("f955-shop-digit")
    seller = shop_manager(space)
    for params in ({"buyer": SUP}, {"product": SUP}, {"q": SUP}, {"q": f"#{SUP}"}):
        response = client(seller).get(f"/api/v1/admin/makerspaces/{space.pk}/shop/orders/", params)
        assert response.status_code == 200, (params, response.content)


def test_bookings_queue_ignores_unicode_digit_search():
    from tests.bookings.test_queue_windows_dux4 import world
    tenant, _room, client = world("f955-book-digit")
    response = client.get(f"/api/v1/admin/makerspaces/{tenant.pk}/bookings/", {"status": "all", "q": f"#{SUP}"})
    assert response.status_code == 200, response.content


def test_payment_ledger_ignores_unicode_digit_search():
    space, _staff, _charge = pending_charge("f955-pay-digit")
    client = authenticated_client(staff_account(space, "f955-pay-digit-sm", "space_manager"))
    response = client.get(reverse("payment-reconciliation-list", args=[space.pk]), {"q": f"#{SUP}"})
    assert response.status_code == 200, response.content


def test_guest_pass_list_ignores_unicode_digit_filters():
    from tests.makerspaces.l4_helpers import space_with_manager
    from tests.makerspaces.test_guest_pass_api import _on
    space, manager = space_with_manager("f955-gp-digit")
    _on(space)
    client = authenticated_client(manager)
    for key in ("id", "sponsor", "holder", "event"):
        response = client.get(reverse("admin-guest-passes", args=[space.pk]), {key: SUP})
        assert response.status_code == 200, (key, response.content)


def test_ascii_int_helper_bounds():
    from apps.core.ascii_int import ascii_int
    assert ascii_int(" 42 ") == 42
    assert ascii_int(None) is None
    for bad in (SUP, "\u0663", "0", "-1", "1.5", "", "9" * 30):
        assert ascii_int(bad) is None, bad


# --- finding 4: an email match is only offered to a viewer who may see emails ------------------------------------

def test_payment_search_matches_email_only_for_manage_members_holders():
    # The only built-in role holding VIEW_FINANCE (Space Manager) also holds MANAGE_MEMBERS, so the viewer who may
    # list payments WITHOUT seeing emails is the Event Manager, admitted to the event-registration listing alone.
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.models import Event, EventRegistration
    space, staff, charge = pending_charge("f955-pay-mail")
    start = timezone.now() + timedelta(days=1)
    event = Event.objects.create(makerspace=space, title="Open workshop", starts_at=start, ends_at=start + timedelta(hours=1))
    registration = EventRegistration.objects.create(event=event, member=charge.member, name="p", email="p@example.test", phone="1")
    charge.subject_type, charge.subject_id = "event_registration", registration.pk
    charge.save(update_fields=["subject_type", "subject_id"])
    email = "payer955@example.test"
    User.objects.filter(pk=charge.member_id).update(email=email)
    url = reverse("payment-reconciliation-list", args=[space.pk])
    events_only = authenticated_client(custom_role_member(space, "f955-evt", [rbac.Action.MANAGE_EVENTS]))
    manager = authenticated_client(staff_account(space, "f955-pay-mgr", "space_manager"))
    params = {"q": email, "subject_type": "event_registration"}
    assert events_only.get(url, params).json()["count"] == 0
    control = {"q": charge.member.username, "subject_type": "event_registration"}  # the viewer can list; email alone is hidden
    assert [row["id"] for row in events_only.get(url, control).json()["results"]] == [charge.pk]
    assert [row["id"] for row in manager.get(url, params).json()["results"]] == [charge.pk]


def test_booking_search_matches_email_only_for_manage_members_holders():
    from tests.bookings.test_queue_windows_dux4 import book, world
    tenant, room, manager = world("f955-book-mail")
    person = make_user("f955-booker")  # make_user always sets its own email; override it below
    person.email = "booker955@example.test"
    person.save(update_fields=["email"])
    row = book(room, 4, member=person)
    url = f"/api/v1/admin/makerspaces/{tenant.pk}/bookings/"
    only_bookings = authenticated_client(custom_role_member(tenant, "f955-bk", [rbac.Action.MANAGE_BOOKINGS]))
    assert only_bookings.get(url, {"status": "all", "q": "booker955@"}).json()["count"] == 0
    assert [r["id"] for r in manager.get(url, {"status": "all", "q": "booker955@"}).json()["results"]] == [row.pk]


def test_shop_order_search_matches_email_only_for_manage_members_holders():
    from tests.shop.helpers import client, line, manager, member, product, shop_manager, shop_space
    from tests.shop.test_order_queue_counts_dux4 import sale
    space = shop_space("f955-shop-mail")
    seller = shop_manager(space)
    buyer = member(space, "f955buyer")
    User.objects.filter(pk=buyer.pk).update(email="f955buyer@example.test")
    _product, variant = product(space, seller, price="10.00", stock=10)
    order = sale(space, seller, variant, buyer)
    url = f"/api/v1/admin/makerspaces/{space.pk}/shop/orders/"
    assert client(seller).get(url, {"q": "f955buyer@"}).json()["count"] == 0
    assert [r["id"] for r in client(manager(space)).get(url, {"q": "f955buyer@"}).json()["results"]] == [order.pk]


# --- finding 5: the sponsor resolves through THIS space's memberships ------------------------------------------

def test_guest_pass_sponsor_must_belong_to_this_space():
    from tests.makerspaces.l4_helpers import space_with_manager
    from tests.makerspaces.guest_invite_help import known_here
    from tests.makerspaces.test_guest_pass_api import _member, _on
    from tests.makerspaces.test_membership_j1 import user
    space, manager = space_with_manager("f955-gp-sponsor")
    _on(space)
    client = authenticated_client(manager)
    url = reverse("admin-guest-passes", args=[space.pk])
    guest = known_here(space, user("f955-guest"))
    stranger = user("f955-stranger")  # exists on the platform, holds nothing here
    refused = client.post(url, {"holder_email": guest.email, "sponsor_id": stranger.pk}, format="json")
    missing = client.post(url, {"holder_email": guest.email, "sponsor_id": 10**9}, format="json")
    assert refused.status_code == missing.status_code == 404  # indistinguishable: no platform-wide id probe
    sponsor = _member(space, "f955-real-sponsor")
    ok = client.post(url, {"holder_email": guest.email, "sponsor_id": sponsor.pk}, format="json")
    assert ok.status_code in (200, 201), ok.content
