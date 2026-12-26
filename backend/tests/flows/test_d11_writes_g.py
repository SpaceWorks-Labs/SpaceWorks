"""Success and refusal cells that no other test held for these staff writes (registered for D11).

`tests/census/named_proofs_rows_g_census_D11.py` names these beside the tests that already proved the rest.
"""
from decimal import Decimal

import pytest
from django.urls import resolve, reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import EventIdCard, EventSponsor
from apps.id_programmes.models import IdProgrammeCard
from apps.makerspaces.models import Makerspace
from apps.operations.models import StocktakeSchedule
from apps.payments.price_drop import open_items
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.http_tenant_resolution import declaration_for
from tests.card_designs.flow_cd_world import rich_world
from tests.events.route_helpers_cx11a_a3 import command, model, send
from tests.events.test_application_staff_routes_cx11a_a3 import credential_keys  # noqa: F401 - autouse fixture
from tests.events.test_card_routes_conditions_mod2b import world as card_world
from tests.events.test_event_state_shifts_evtgc import _move_shift, _world as shift_world
from tests.events.test_paid_place_money_back import empty_place  # noqa: F401 - fixture
from tests.machines.eta_helpers import world as machine_world
from tests.machines.test_persona_fx_machines_board import failed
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


def _event_world(slug):
    w = rich_world(slug)
    sponsor = EventSponsor.objects.create(event=w.event, makerspace=w.space, label="Sponsor")
    schedule = StocktakeSchedule.objects.create(makerspace=w.space, name="Shelf", interval_days=30,
                                                next_due=timezone.localdate())
    return w, sponsor, schedule


def _target(route, empty_place):
    """`(client, space_id, method, url, body)` for one write, every id real."""
    name, method = route
    if name == "admin-event-order-seat-give-back":
        _event, staff, order, seat = empty_place()
        return authenticated_client(staff), order.makerspace_id, method, reverse(name, args=[order.pk, seat.pk]), {}
    if name == "events-programme-admin-shift-signup-no-show":
        space, client, _rows, event, signup, _shift = shift_world("published")
        return client, space.pk, method, reverse(name, args=[event.pk, signup.pk]), command(1)
    if name in ("admin-machine-service-request-close-failed", "admin-machine-required-quiz"):
        w = machine_world("d11g-closed")
        pk = failed(w, "Job", "staff_decide").pk if "close" in name else w.machines[0].pk
        return authenticated_client(w.staff), w.space.pk, method, reverse(name, args=[pk]), {"quiz_id": None}
    w, sponsor, schedule = _event_world("d11g-closed")
    space = w.space.pk
    ids, body = {
        "admin-event-id-card-reissue": ([w.ec.pk], {}),
        "admin-event-registration-requote": ([w.ec.registration_id], {"amount": "1.00"}),
        "admin-event-badge-desk": ([w.event.pk], {"checkin_token": str(w.ec.registration.checkin_token)}),
        "events-programme-admin-sponsors-list": ([w.event.pk], command(0, label="New")),
        "events-programme-admin-sponsors-detail": ([w.event.pk, sponsor.pk], command(1, label="New")),
        "admin-id-programme-card-erase": ([w.pc.pk], {}),
        "admin-presence-my-screen-privacy": ([space], {"hidden_from_screens": True}),
        "price-drop-open-item-settle": ([space], {"registration_id": 1, "payment_id": 1, "amount": "1.00"}),
        "hardware_requests:staff-send-reminders": ([space], {"request_ids": [1]}),
        "admin-makerspace-setup-areas": ([space], {"areas": []}),
        "stocktake-schedules": ([space], {"name": "New", "interval_days": 7}),
        "stocktake-schedule-detail": ([space, schedule.pk], {}),
    }[name]
    return authenticated_client(w.sm), space, method, reverse(name, args=ids), body


WRITES = [(name, method) for method, name, _ids in SIGNED_OUT]
# The switch each write sits behind. A price drop's money and the area chooser itself have none.
SWITCH = {name: "events" for name, _ in WRITES if "event" in name}
SWITCH.update({
    "admin-id-programme-card-erase": "membership",
    "admin-machine-service-request-close-failed": "machine_service",
    "admin-machine-required-quiz": "machines",
    "admin-presence-my-screen-privacy": "presence",
    "hardware_requests:staff-send-reminders": "request_workflow",
    "stocktake-schedules": "stocktake",
    "stocktake-schedule-detail": "stocktake",
})


def _send(client, method, url, body):
    headers = {"HTTP_IDEMPOTENCY_KEY": str(body["operation_id"])} if "operation_id" in body else {}
    if method == "delete" and "operation_id" in body:
        url += f"?expected_version={body['expected_version']}"
    return getattr(client, method)(url, body, format="json", **headers)


@pytest.mark.parametrize("route", [r for r in WRITES if r[0] in SWITCH], ids=lambda r: f"{r[0]}-{r[1]}")
def test_a_switched_off_module_refuses_the_write(route, request):
    client, space_id, method, url, body = _target(route, request.getfixturevalue("empty_place"))
    space = Makerspace.objects.get(pk=space_id)
    space.enabled_modules = sorted(set(space.enabled_modules or []) - {SWITCH[route[0]]})
    space.save(update_fields=["enabled_modules"])
    before = AuditLog.objects.count()
    response = _send(client, method, url, body)
    assert response.status_code == 404, (response.status_code, response.content[:300])
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("state", ["suspended", "read_only", "archived"])
@pytest.mark.parametrize("route", WRITES, ids=lambda r: f"{r[0]}-{r[1]}")
def test_a_closed_space_refuses_the_write(route, state, request):
    client, space_id, method, url, body = _target(route, request.getfixturevalue("empty_place"))
    if state == "read_only":
        SpaceControlState.objects.update_or_create(makerspace_id=space_id, defaults={
            "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})
    elif state == "suspended":
        Makerspace.objects.filter(pk=space_id).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    else:
        Makerspace.objects.filter(pk=space_id).update(archived_at=timezone.now())
    before = AuditLog.objects.count()
    response = _send(client, method, url, body)
    assert response.status_code in {403, 404, 423}, (response.status_code, response.content[:300])
    assert AuditLog.objects.count() == before


@pytest.mark.parametrize("method,name,ids", SIGNED_OUT)
def test_every_write_passes_the_one_gate_for_paused_read_only_and_moving_spaces(method, name, ids):
    declared = declaration_for(resolve(reverse(name, args=[1] * ids)), method.upper())
    assert declared is not None and declared.tenant_scoped, name
