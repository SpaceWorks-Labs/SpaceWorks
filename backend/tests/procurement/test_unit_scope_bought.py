"""unit-scope-wider-3 S1 (decision 2296): limited staff record the purchase of their own unit's items only."""
from types import SimpleNamespace as NS

import pytest

from apps.accounts import rbac
from apps.makerspaces import staff_limits
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models_ledger_entries import LedgerEntry
from apps.procurement import access
from apps.procurement.models import ToBuyItem
from apps.procurement.serializers import ToBuyItemSerializer
from tests.admin_api.unit_scope_3_support import ACTOR, refused
from tests.fixed_roles.helpers import staff_account
from tests.procurement.test_mark_bought import space_with, url
from tests.return_helpers import authenticated_client, make_member
from tests.unit_scope_helpers import confine, refused as refused_response, units


def _item(kind="hardware", created_by_id=None):
    return ToBuyItem(makerspace_id=7, kind=kind, name="Glue", created_by_id=created_by_id)


def test_an_item_belongs_to_the_unit_of_the_person_who_added_it(monkeypatch):
    asked = []
    answer = {"people": {3, 4}}
    monkeypatch.setattr(staff_limits, "visible_user_ids",
                        lambda actor, space_id, action: asked.append(action) or answer["people"])
    access.require_own_unit(ACTOR, _item(created_by_id=4))
    assert refused(access.require_own_unit, ACTOR, _item(created_by_id=9))
    assert refused(access.require_own_unit, ACTOR, _item(kind="printing"))  # raised by the system: no unit
    assert asked == [rbac.Action.EDIT_INVENTORY] * 2 + [rbac.Action.MANAGE_PRINTING]
    answer["people"] = None  # whole-space staff
    access.require_own_unit(ACTOR, _item(created_by_id=9))
    access.require_own_unit(ACTOR, _item())


def test_the_list_says_which_items_are_not_the_units_and_asks_once_per_stream(monkeypatch):
    asked = []
    monkeypatch.setattr(access, "people_of_own_unit",
                        lambda actor, space_id, kind: asked.append(kind) or {4})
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
