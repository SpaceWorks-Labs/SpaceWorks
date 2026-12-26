"""Success and refusal cells that no other test held for these staff writes (registered for D11).

`tests/census/named_proofs_rows_g_census_D11.py` names these beside the tests that already proved the rest.
"""
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import EventIdCard
from apps.id_programmes.models import IdProgrammeCard
from apps.payments.price_drop import open_items
from tests.card_designs.flow_cd_world import rich_world
from tests.events.route_helpers_cx11a_a3 import command, model, send
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.events.test_card_routes_conditions_mod2b import world as card_world
from tests.events.test_event_state_shifts_evtgc import _move_shift, _world as shift_world
from tests.payments.refund_case_helpers import member as community_member
from tests.payments.refund_case_helpers import membership_charge, space_with_currency
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db

SIGNED_OUT = [
    ("post", "admin-event-id-card-reissue", 1), ("post", "admin-event-order-seat-give-back", 2),
    ("post", "admin-event-registration-requote", 1), ("post", "admin-event-badge-desk", 1),
    ("post", "events-programme-admin-shift-signup-no-show", 2), ("post", "events-programme-admin-sponsors-list", 1),
    ("delete", "events-programme-admin-sponsors-detail", 2), ("patch", "events-programme-admin-sponsors-detail", 2),
    ("post", "admin-id-programme-card-erase", 1), ("post", "admin-machine-service-request-close-failed", 1),
    ("patch", "admin-machine-required-quiz", 1), ("patch", "admin-presence-my-screen-privacy", 1),
    ("post", "price-drop-open-item-settle", 1), ("post", "hardware_requests:staff-send-reminders", 1),
    ("post", "admin-makerspace-setup-areas", 1), ("post", "stocktake-schedules", 1),
    ("delete", "stocktake-schedule-detail", 2),
]


@pytest.mark.parametrize("method,name,ids", SIGNED_OUT)
def test_signed_out_callers_are_refused_before_anything_is_looked_up(method, name, ids):
    before = AuditLog.objects.count()
    response = getattr(APIClient(), method)(reverse(name, args=[1] * ids), {}, format="json")
    assert response.status_code == 401, (name, response.status_code)
    assert AuditLog.objects.count() == before


def test_staff_issue_a_revoked_event_card_again():
    w = card_world("d11g-reissue")
    client = authenticated_client(w.sm)
    revoked = client.post(reverse("admin-event-id-card-revoke", args=[w.card.pk]), {"reason": "Lost"}, format="json")
    assert revoked.status_code == 200, revoked.data
    before = AuditLog.objects.filter(makerspace=w.space, action="event_card.issued").count()

    response = client.post(reverse("admin-event-id-card-reissue", args=[w.card.pk]), {}, format="json")

    assert response.status_code == 200, response.data
    card = EventIdCard.objects.get(registration=w.registration, status="active")
    assert card.pk != w.card.pk
    assert AuditLog.objects.filter(makerspace=w.space, action="event_card.issued").count() == before + 1


def test_the_badge_desk_scan_is_concealed_from_a_member_and_another_space():
    w = card_world("d11g-desk")
    url = reverse("admin-event-badge-desk", args=[w.event.pk])
    body = {"checkin_token": str(w.registration.checkin_token)}
    before = AuditLog.objects.count()
    for user in (w.attendee, w.outsider):
        response = authenticated_client(user).post(url, body, format="json")
        assert response.status_code == 404, response.status_code
        assert w.registration.name not in response.content.decode()
    assert AuditLog.objects.count() == before


def test_a_no_show_is_refused_to_a_member_and_concealed_from_another_space():
    space, _client, _rows, event, signup, shift = shift_world("published")
    _move_shift(shift, True)
    foreign = authenticated_client(make_member("d11g-noshow-away", make_space("d11g-noshow-away")))
    local = authenticated_client(make_member("d11g-noshow-member", space, membership_role="member", role="requester"))
    ids = {"pk": event.pk, "signup_id": signup.pk}
    before = AuditLog.objects.count()

    theirs = send(foreign, "admin-shift-signup-no-show", ids, command(signup.version))
    missing = send(foreign, "admin-shift-signup-no-show", {"pk": event.pk + 999, "signup_id": signup.pk},
                   command(signup.version))
    assert (theirs.status_code, theirs.data.get("code")) == (missing.status_code, missing.data.get("code"))
    assert theirs.status_code == 404
    assert send(local, "admin-shift-signup-no-show", ids, command(signup.version)).status_code in {403, 404}

    assert not model("EventShiftAttendance").objects.filter(signup=signup, state="no_show").exists()
    assert AuditLog.objects.count() == before


def _open_item(slug):
    space = space_with_currency(slug)
    manager = make_member(f"{slug}-manager", space)
    payment = membership_charge(space, community_member(f"{slug}-guest", space))
    open_items.record(manager, space, 4101, payment, Decimal("5.00"))
    body = {"registration_id": 4101, "payment_id": payment.pk, "amount": "5.00"}
    return space, manager, body


def _settled(space):
    return AuditLog.objects.filter(makerspace=space, action=open_items.SETTLED)


def test_a_finance_approver_settles_an_open_price_drop_item_once():
    space, manager, body = _open_item("d11g-drop")
    client = authenticated_client(manager)
    url = reverse("price-drop-open-item-settle", args=[space.pk])
    changed = client.post(url, {**body, "amount": "4.00"}, format="json")
    assert changed.status_code == 409 and not _settled(space).exists()

    response = client.post(url, body, format="json")

    assert response.status_code == 204, response.data
    assert open_items.open_items(space.pk) == []
    assert _settled(space).get().actor_id == manager.pk
    assert client.post(url, body, format="json").status_code == 404
    assert _settled(space).count() == 1


def test_a_price_drop_item_is_not_settled_by_outsiders():
    space, _manager, body = _open_item("d11g-drop-no")
    other, away, _ = _open_item("d11g-drop-away")
    url = reverse("price-drop-open-item-settle", args=[space.pk])
    local = make_member("d11g-drop-member", space, membership_role="member", role="requester")
    for user in (local, away):
        assert authenticated_client(user).post(url, body, format="json").status_code in {403, 404}
    # A manager naming another space's item inside their own space is told it is not there.
    own = reverse("price-drop-open-item-settle", args=[other.pk])
    assert authenticated_client(away).post(own, body, format="json").status_code == 404
    assert not _settled(space).exists() and not _settled(other).exists()


def test_setup_areas_and_card_erasure_are_refused_to_a_plain_member():
    w = rich_world("d11g-plain")
    local = authenticated_client(w.mem)
    before = AuditLog.objects.count()
    areas = local.post(reverse("admin-makerspace-setup-areas", args=[w.space.pk]), {"areas": []}, format="json")
    erased = local.post(reverse("admin-id-programme-card-erase", args=[w.pc.pk]), {}, format="json")
    assert areas.status_code in {403, 404} and erased.status_code in {403, 404}
    assert "a@example.com" not in erased.content.decode()
    assert IdProgrammeCard.objects.get(pk=w.pc.pk).email == "a@example.com"
    assert AuditLog.objects.count() == before
