"""Decision 787: booking and event-registration bulk decisions get a request-level authority gate.

Staff standing without the base action or any grant -> 403 for the whole call, a member -> 404, and a caller
holding a grant on only some of the named resources still gets the batch, failing the others per item (409 body).
"""
import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.bookings.models import BookingSpaceStaffGrant
from apps.events.contributions.models_roles import EventGrantEntitlement
from apps.events.models import EventStaffGrant
from tests.completeness.test_bulk_lookup_contract import _row, _space, _url
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db

KINDS = [
    pytest.param("bookings", marks=pytest.mark.area_bookings),
    pytest.param("event-registrations", marks=pytest.mark.area_events),
]


def _world(kind, slug):
    space = _space(slug)
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.staff_grants"})
    space.save(update_fields=["enabled_features"])
    manager = staff_account(space, f"{slug}-manager", "space_manager")
    borrower = User.objects.create_user(f"{slug}-borrower", email=f"{slug}-b@example.test", access_status="active")
    return space, manager, borrower, [_row(kind, space, borrower, manager) for _ in range(2)]


def _grant(kind, space, grantee, manager, row):
    if kind == "bookings":
        BookingSpaceStaffGrant.objects.create(makerspace=space, space=row.space, user=grantee,
                                              granted_by=manager, permissions=["manage_reservations"])
        return
    grant = EventStaffGrant.objects.create(makerspace=space, event=row.event, user=grantee,
                                           granted_by=manager, permissions=["manage_registrations"])
    EventGrantEntitlement.objects.create(event=row.event, makerspace=space, grant=grant, source_kind="manual",
                                         permissions=["manage_registrations"], created_by=manager)


@pytest.mark.parametrize("kind", KINDS)
def test_staff_without_action_or_grant_gets_403_and_member_404(kind):
    space, manager, borrower, rows = _world(kind, f"g787-{kind}-deny")
    staff = staff_account(space, f"g787-{kind}-inv", "inventory_manager")
    member = User.objects.create_user(f"g787-{kind}-member", email="m787@example.test", access_status="active")
    url = _url(kind, "approve", space)
    body = {"ids": [row.pk for row in rows]}
    staff_response = authenticated_client(staff).post(url, body, format="json")
    assert staff_response.status_code == 403
    assert authenticated_client(member).post(url, body, format="json").status_code == 404
    for row in rows:
        row.refresh_from_db()
        assert row.status in ("pending", "pending_approval")


@pytest.mark.parametrize("kind", KINDS)
def test_module_off_answers_ahead_of_the_staff_403(kind):
    space, _, _, rows = _world(kind, f"g787-{kind}-off")
    staff = staff_account(space, f"g787-{kind}-off-inv", "inventory_manager")
    module = "bookings" if kind == "bookings" else "events"
    space.enabled_modules = [key for key in space.enabled_modules if key != module]
    space.save(update_fields=["enabled_modules"])
    response = authenticated_client(staff).post(_url(kind, "approve", space),
                                               {"ids": [row.pk for row in rows]}, format="json")
    assert response.status_code == 404


@pytest.mark.parametrize("kind", KINDS)
def test_partial_grants_pass_the_gate_and_fail_per_item(kind):
    space, manager, borrower, rows = _world(kind, f"g787-{kind}-part")
    grantee = User.objects.create_user(f"g787-{kind}-grantee", email="g787@example.test",
                                       access_status="active", email_verified_at=timezone.now())
    _grant(kind, space, grantee, manager, rows[0])
    client = authenticated_client(grantee)
    url = _url(kind, "reject", space)
    response = client.post(url, {"ids": [rows[0].pk, rows[1].pk], "reason": "Reviewed"}, format="json")
    assert response.status_code == 409
    assert response.json()["code"] == "bulk_failed"
    assert response.json()["failed_id"] == rows[1].pk
    ok = client.post(url, {"ids": [rows[0].pk], "reason": "Reviewed"}, format="json")
    assert ok.status_code == 200


@pytest.mark.parametrize("kind", KINDS)
def test_grant_in_one_space_never_opens_a_batch_naming_another_spaces_rows(kind):
    space_a, manager_a, _, rows_a = _world(kind, f"g787-{kind}-xa")
    space_b, _, _, rows_b = _world(kind, f"g787-{kind}-xb")
    grantee = User.objects.create_user(f"g787-{kind}-xgrantee", email="g787x@example.test",
                                       access_status="active", email_verified_at=timezone.now())
    _grant(kind, space_a, grantee, manager_a, rows_a[0])
    client = authenticated_client(grantee)
    url = _url(kind, "reject", space_a)
    mixed = client.post(url, {"ids": [rows_a[0].pk, rows_b[0].pk], "reason": "Reviewed"}, format="json")
    assert mixed.status_code == 409
    assert mixed.json() == {"code": "bulk_failed", "detail": "Nothing was changed: one item could not be decided.",
                            "failed_id": rows_b[0].pk, "cause": "not_found"}
    for row in (rows_a[0], rows_b[0]):
        row.refresh_from_db()
        assert row.status in ("pending", "pending_approval")


def _shape(response, failed_id):
    body = response.json()
    if "failed_id" in body:
        assert body.pop("failed_id") == failed_id
    return response.status_code, body


@pytest.mark.parametrize("kind", KINDS)
def test_foreign_only_and_missing_only_batches_are_indistinguishable(kind):
    """Decision 790: the whole-call status never reveals whether a foreign id exists."""
    space_a, manager_a, _, rows_a = _world(kind, f"g790-{kind}-a")
    _, _, _, rows_b = _world(kind, f"g790-{kind}-b")
    granted = User.objects.create_user(f"g790-{kind}-granted", email="g790g@example.test",
                                       access_status="active", email_verified_at=timezone.now())
    _grant(kind, space_a, granted, manager_a, rows_a[0])
    plain_staff = staff_account(space_a, f"g790-{kind}-inv", "inventory_manager")
    member = User.objects.create_user(f"g790-{kind}-member", email="m790@example.test", access_status="active")
    url = _url(kind, "reject", space_a)
    foreign, missing = rows_b[0].pk, max(row.pk for row in rows_b) + 1000
    for actor in (manager_a, granted, plain_staff, member):
        client = authenticated_client(actor)
        got_foreign = _shape(client.post(url, {"ids": [foreign], "reason": "No"}, format="json"), foreign)
        got_missing = _shape(client.post(url, {"ids": [missing], "reason": "No"}, format="json"), missing)
        assert got_foreign == got_missing, actor.username
    assert got_foreign[0] == 404  # the member, last: no authority, no standing
    for actor, expected in ((manager_a, 409), (granted, 409), (plain_staff, 403)):
        response = authenticated_client(actor).post(url, {"ids": [foreign], "reason": "No"}, format="json")
        assert response.status_code == expected, actor.username
    for row in rows_b:
        row.refresh_from_db()
        assert row.status in ("pending", "pending_approval")


def test_request_bulk_gate_ignores_row_spaces_790():
    space_a, manager_a, _, _ = _world("bookings", "g790-req-a")
    _, _, borrower_b, _ = _world("bookings", "g790-req-b")
    foreign = _row("requests", space_a.__class__.objects.get(slug="g790-req-b"), borrower_b, manager_a)
    member = User.objects.create_user("g790-req-member", email="m790r@example.test", access_status="active")
    url = _url("requests", "accept", space_a)
    missing = foreign.pk + 1000
    for actor, expected in ((manager_a, 409), (member, 404)):
        client = authenticated_client(actor)
        got = [client.post(url, {"ids": [pk]}, format="json") for pk in (foreign.pk, missing)]
        assert [r.status_code for r in got] == [expected, expected]
        a, b = (r.json() for r in got)
        if expected == 409:
            assert (a.pop("failed_id"), b.pop("failed_id")) == (foreign.pk, missing)
        assert a == b
    foreign.refresh_from_db()
    assert foreign.status == "pending_approval"
