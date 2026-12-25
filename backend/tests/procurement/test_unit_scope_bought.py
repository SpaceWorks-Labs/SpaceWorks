"""unit-scope-wider-3 S1 (decision 2296): limited staff record the purchase of their own unit's items only."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces import staff_limits
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models_ledger_entries import LedgerEntry
from apps.procurement import access, views_items
from apps.procurement.models import ToBuyItem
from apps.procurement.serializers import ToBuyItemSerializer
from tests.admin_api.unit_scope_3_support import ACTOR, refused
from tests.fixed_roles.helpers import staff_account
from tests.procurement.test_mark_bought import space_with, url
from tests.return_helpers import authenticated_client, make_member
from tests.unit_scope_helpers import also_member, confine, refused as refused_response, units


LIMITED = timezone.now()


def _item(kind="hardware", created_by_id=None, created_at=LIMITED):
    return ToBuyItem(makerspace_id=7, kind=kind, name="Glue", created_by_id=created_by_id, created_at=created_at)


def test_an_item_belongs_to_the_unit_of_the_person_who_added_it(monkeypatch):
    asked = []
    answer = {"people": {3: LIMITED, 4: LIMITED}}
    monkeypatch.setattr(staff_limits, "unit_staff_since",
                        lambda actor, space_id, action: asked.append(action) or answer["people"])
    access.require_own_unit(ACTOR, _item(created_by_id=4))
    assert refused(access.require_own_unit, ACTOR, _item(created_by_id=9))
    assert refused(access.require_own_unit, ACTOR, _item(kind="printing"))  # raised by the system: no unit
    assert asked == [rbac.Action.EDIT_INVENTORY] * 2 + [rbac.Action.MANAGE_PRINTING]
    assert refused(access.require_own_unit, ACTOR, _item(created_by_id=4, created_at=LIMITED - timedelta(seconds=1)))
    answer["people"] = None  # whole-space staff
    access.require_own_unit(ACTOR, _item(created_by_id=9))
    access.require_own_unit(ACTOR, _item())


def test_the_list_says_which_items_are_not_the_units_and_asks_once_per_stream(monkeypatch):
    asked = []
    monkeypatch.setattr(access, "people_of_own_unit",
                        lambda actor, space_id, kind: asked.append(kind) or {4: LIMITED})
    serializer = ToBuyItemSerializer(context={"request": NS(user=ACTOR)})
    assert [serializer.get_outside_own_unit(_item(created_by_id=pk)) for pk in (4, 9, None)] == [False, True, True]
    assert asked == ["hardware"]
    assert ToBuyItemSerializer().get_outside_own_unit(_item()) is False


@pytest.mark.django_db
def test_a_limited_manager_marks_only_the_units_item_bought():
    space = space_with("wider3-bought")
    boss, lead = staff_account(space, "bought-boss"), staff_account(space, "bought-lead")
    far = make_member("bought-far", space, MakerspaceMembership.Role.INVENTORY_MANAGER)
    inside, outside = units(space)
    confine(space, lead, inside)
    confine(space, far, outside)
    own, theirs, raised = (ToBuyItem.objects.create(makerspace=space, kind="hardware", name=name, created_by=who)
                           for name, who in (("Own", lead), ("Theirs", far), ("Raised", None)))
    body = {"amount": "10.00", "method": "cash"}
    api = authenticated_client(lead)
    for item in (theirs, raised):
        assert refused_response(api.post(url(item), body, format="json"))
        item.refresh_from_db()
        assert item.status == "requested"
    assert not LedgerEntry.objects.exists()
    listing = {row["name"]: row["outside_own_unit"] for row in
               api.get(f"/api/v1/procurement/makerspace/{space.pk}/to-buy").json()["results"]}
    assert listing == {"Own": False, "Theirs": True, "Raised": True}
    assert api.post(url(own), body, format="json").status_code == 200
    for item in (theirs, raised):
        assert authenticated_client(boss).post(url(item), body, format="json").status_code == 200


def test_setting_the_status_to_received_asks_the_same_question(monkeypatch):
    """L3: PATCH reaches "received" too, so it must not be a way around "Mark bought"."""
    item = _item(created_by_id=9)
    item.status = "ordered"
    for name in ("lock_makerspaces", "require_item_switch"):
        monkeypatch.setattr(views_items, name, lambda *_a, **_k: None)
    monkeypatch.setattr(views_items, "_scoped_items", lambda _user: NS(select_for_update=lambda: None))
    monkeypatch.setattr(views_items, "get_object_or_404", lambda *_a, **_k: item)
    monkeypatch.setattr(views_items, "purchase_recorded", lambda *_a, **_k: False)
    monkeypatch.setattr(access, "scope_items", lambda *_a: None)
    monkeypatch.setattr(access, "people_of_own_unit", lambda *_a: {4: LIMITED})

    class Passed(Exception):
        pass

    def passed(*_a):
        raise Passed

    monkeypatch.setattr(access, "validate_machine_type", passed)
    view = NS(request=NS(user=ACTOR), _assert_can_manage=lambda _item: None)
    write = lambda **changes: views_items.ToBuyDetailView.perform_update.__wrapped__(
        view, NS(instance=item, validated_data=changes))
    save = lambda status: write(status=status)
    assert refused(save, "received")
    assert refused(write, actual_unit_cost=Decimal("4.00"))  # F6: what was spent, without "bought"
    for harmless in ({"estimated_unit_cost": Decimal("4.00")}, {"actual_unit_cost": None}):  # None: as stored
        with pytest.raises(Passed):
            write(**harmless)
    with pytest.raises(Passed):
        save("approved")
    item.created_by_id = 4
    for changes in ({"status": "received"}, {"actual_unit_cost": Decimal("4.00")}):
        with pytest.raises(Passed):
            write(**changes)


@pytest.mark.django_db
def test_a_limited_manager_receives_only_the_units_item():
    space = space_with("wider3-received")
    lead = staff_account(space, "received-lead")
    confine(space, lead, units(space)[0])
    own, raised = (ToBuyItem.objects.create(makerspace=space, kind="hardware", name=name, created_by=who, status="ordered")
                   for name, who in (("Own", lead), ("Raised", None)))
    patch = lambda item: authenticated_client(lead).patch(
        f"/api/v1/procurement/to-buy/{item.pk}", {"status": "received"}, format="json")
    assert refused_response(patch(raised))
    raised.refresh_from_db()
    assert raised.status == "ordered"
    assert patch(own).status_code == 200


@pytest.mark.django_db
def test_what_whole_space_staff_asked_for_is_no_units_item():
    """F5 and F6: the boss is a member of the unit too, and a colleague was limited after they asked."""
    space = space_with("wider3-origin")
    boss, colleague, lead = (staff_account(space, f"origin-{name}") for name in ("boss", "colleague", "lead"))
    inside, _outside = units(space)
    also_member(space, boss, inside)
    add = lambda name, who: ToBuyItem.objects.create(makerspace=space, kind="hardware", name=name, created_by=who,
                                                     status="ordered")
    shared = [add("Boss and member", boss), add("Before the limit", colleague)]
    confine(space, colleague, inside)
    confine(space, lead, inside)
    own = add("After the limit", colleague)
    api = authenticated_client(lead)
    patch = lambda client, item, **body: client.patch(f"/api/v1/procurement/to-buy/{item.pk}", body, format="json")
    before = list(ToBuyItem.objects.order_by("pk").values())
    for item in shared:
        assert refused_response(api.post(url(item), {"amount": "10.00", "method": "cash"}, format="json"))
        assert refused_response(patch(api, item, status="received"))
        assert refused_response(patch(api, item, actual_unit_cost="4.00"))
    assert list(ToBuyItem.objects.order_by("pk").values()) == before and not LedgerEntry.objects.exists()
    listing = {row["name"]: row["outside_own_unit"] for row in
               api.get(f"/api/v1/procurement/makerspace/{space.pk}/to-buy").json()["results"]}
    assert listing == {"Boss and member": True, "Before the limit": True, "After the limit": False}
    assert patch(api, shared[0], estimated_unit_cost="4.00").status_code == 200
    assert patch(api, own, actual_unit_cost="4.00").status_code == 200
    assert patch(api, own, status="received").status_code == 200
    assert patch(authenticated_client(boss), shared[0], actual_unit_cost="4.00").status_code == 200
    space.staff_unit_scope_rows.all().delete()
    assert patch(authenticated_client(lead), shared[1], status="received").status_code == 200
