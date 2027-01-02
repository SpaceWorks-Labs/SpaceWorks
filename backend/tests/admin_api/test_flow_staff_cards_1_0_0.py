"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): member cards and staff cards edited by staff, in every card state."""

import pytest
from django.urls import reverse

from apps.makerspaces import member_card_services as cards
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, setup
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_ev_support import disable

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff cards 19!"


def _url(name, **kwargs):
    return reverse(name, kwargs=kwargs)


def _staff_clients(space, tag, *slugs):
    return [client_for(make_staff(space, username=f"fsc-{tag}-{slug}", password=PASSWORD, role_slug=slug,
                                  access_status="active"), space, False) for slug in slugs]


def test_member_card_routes_by_card_state():
    space, actor, client, foreign, (first, second) = setup(False)
    issue = _url("admin-member-card-issue", makerspace_id=space.pk, membership_id=first.pk)
    live = client.post(issue, {"printed_name": "Holder"}, format="json")
    assert live.status_code == 201, live.data  # no card yet: issued
    assert client.post(issue, {}, format="json").status_code == 403  # live card: reissue instead
    card_id = live.data["id"]
    template = _url("admin-member-card-template", makerspace_id=space.pk)
    assert client.put(template, {"version": 2, "back_text": "Flow", "include_photo": False},
                      format="json").status_code == 200
    assert client.post(_url("admin-member-card-print", pk=card_id), format="json").status_code == 200
    sheet = _url("admin-member-cards-sheet", makerspace_id=space.pk)
    assert client.post(sheet, {"card_ids": [card_id], "preset": "sheet"}, format="json").status_code == 200
    payload = cards.active_qr(model("MemberCard").objects.get(pk=card_id)).payload
    resolve = _url("admin-member-card-resolve", makerspace_id=space.pk)
    assert client.post(resolve, {"payload": payload}, format="json").data["outcome"] == "ok"
    reissue = _url("admin-member-card-reissue", pk=card_id)
    assert client.post(reissue, {"reason": "lost"}, format="json").status_code == 200
    assert client.post(reissue, {"reason": "nonsense"}, format="json").status_code == 400  # unknown reason
    revoke = _url("admin-member-card-revoke", pk=card_id)
    assert client.post(revoke, {"reason": "revoked", "note": "Desk"}, format="json").status_code == 200
    assert client.post(revoke, {"reason": "revoked", "note": "Again"}, format="json").status_code == 200  # idempotent
    assert client.post(resolve, {"payload": payload}, format="json").data["outcome"] == "revoked"  # the old QR
    assert client.post(reissue, {"reason": "lost"}, format="json").status_code == 403  # revoked: issue a new one
    assert client.post(_url("admin-member-card-print", pk=card_id), format="json").status_code == 403
    assert client.post(sheet, {"card_ids": [card_id], "preset": "sheet"}, format="json").status_code == 400  # none live
    assert client.post(issue, {"printed_name": "Holder again"}, format="json").status_code == 201  # revoked: new card
    MakerspaceMembership.objects.filter(pk=second.pk).update(status="revoked")
    assert client.post(_url("admin-member-card-issue", makerspace_id=space.pk, membership_id=second.pk), {},
                       format="json").status_code == 403  # a revoked membership holds no card


def test_member_card_routes_role_families_and_tenancy():
    space, actor, client, foreign, (first, _second) = setup(False)
    card = cards.issue_card(actor, first, printed_name="Held")
    qr = cards.active_qr(card).payload
    calls = [
        ("post", _url("admin-member-card-issue", makerspace_id=space.pk, membership_id=first.pk), {}),
        ("post", _url("admin-member-card-reissue", pk=card.pk), {"reason": "lost"}),
        ("post", _url("admin-member-card-revoke", pk=card.pk), {"reason": "revoked", "note": "x"}),
        ("post", _url("admin-member-card-print", pk=card.pk), {}),
        ("post", _url("admin-member-cards-sheet", makerspace_id=space.pk), {"preset": "sheet"}),
        ("post", _url("admin-member-card-resolve", makerspace_id=space.pk), {"payload": qr}),
        ("put", _url("admin-member-card-template", makerspace_id=space.pk), {"version": 9, "back_text": "Nope"}),
    ]
    for api in _staff_clients(space, "m", "machine_manager", "inventory_manager"):
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (method, path)
    for method, path, body in calls:
        assert getattr(foreign, method)(path, body, format="json").status_code == 404, (method, path)
    card.refresh_from_db()
    assert card.is_active and card.print_count == 0


def _staff_world():
    space, actor, client, foreign, _members = setup(False)
    disable(space, "membership.staff_cards_auto_issue")
    users = [make_staff(space, username=f"fsc-s{i}", role_slug="technician", access_status="active") for i in range(3)]
    rows = [MakerspaceMembership.staff_tracks.get(user=user, makerspace=space) for user in users]
    return space, client, foreign, rows


def test_staff_card_routes_by_card_state():
    space, client, foreign, (a, b, c) = _staff_world()
    one = _url("admin-staff-cards", makerspace_id=space.pk)
    bulk = _url("admin-staff-cards-bulk-issue", makerspace_id=space.pk)
    issued = client.post(one, {"membership_id": a.pk}, format="json")
    assert issued.status_code == 201, issued.data  # no card yet
    assert client.post(one, {"membership_id": a.pk}, format="json").status_code == 400  # live: reissue instead
    result = client.post(bulk, {"membership_ids": [a.pk, b.pk]}, format="json").data
    assert len(result["issued"]) == 1 and len(result["skipped"]) == 1  # b issued, a skipped
    card = issued.data["id"]
    reissue = _url("admin-staff-card-reissue", pk=card)
    assert client.post(reissue, format="json").status_code == 200
    revoke = _url("admin-staff-card-revoke", pk=card)
    assert client.post(revoke, {}, format="json").status_code == 200
    assert client.post(revoke, {}, format="json").status_code == 200  # idempotent
    assert client.post(reissue, format="json").status_code == 400  # revoked: issue a new one
    assert client.post(one, {"membership_id": a.pk}, format="json").status_code == 201  # revoked: new card
    held_b = model("StaffCard", "card_designs").objects.get(membership=b)
    assert client.post(_url("admin-staff-card-revoke", pk=held_b.pk), {}, format="json").status_code == 200
    assert client.post(bulk, {"membership_ids": [b.pk]}, format="json").data["skipped"] == []  # revoked: issued
    MakerspaceMembership.staff_tracks.filter(pk=c.pk).update(status="revoked")
    assert client.post(one, {"membership_id": c.pk}, format="json").status_code == 400  # not an active staff row


def test_staff_card_routes_role_families_and_tenancy():
    space, client, foreign, (a, b, _c) = _staff_world()
    held = client.post(_url("admin-staff-cards", makerspace_id=space.pk), {"membership_id": a.pk},
                       format="json").data["id"]
    calls = [
        ("post", _url("admin-staff-cards", makerspace_id=space.pk), {"membership_id": b.pk}),
        ("post", _url("admin-staff-cards-bulk-issue", makerspace_id=space.pk), {"membership_ids": [b.pk]}),
        ("post", _url("admin-staff-card-reissue", pk=held), {}),
        ("post", _url("admin-staff-card-revoke", pk=held), {}),
    ]
    for api in _staff_clients(space, "s", "machine_manager", "inventory_manager"):
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (method, path)
    for method, path, body in calls:
        assert getattr(foreign, method)(path, body, format="json").status_code == 404, (method, path)
    assert model("StaffCard", "card_designs").objects.get(pk=held).revoked_at is None
    assert not model("StaffCard", "card_designs").objects.filter(membership=b).exists()
