"""unit-scope-3 r3 F3 (decisions 963, 2240): limited staff give a work order to the people of their own unit only.

The case marked `django_db` needs PostgreSQL; the other does not.
"""
from types import SimpleNamespace as NS

import pytest

from tests.admin_api.unit_scope_3_support import ACTOR, three


def test_a_person_outside_the_reach_cannot_be_chosen(monkeypatch):
    from apps.accounts import rbac
    from apps.maintenance import views_work_orders as views
    from apps.makerspaces import staff_limits

    asked, reach = [], {3, 11}
    monkeypatch.setattr(staff_limits, "visible_user_ids", lambda *args: asked.append(args) or reach)
    order = NS(makerspace_id=7, subject_type="machine", assignee_id=40)
    assert [person for person in (3, 11, 12, 40) if views._may_choose(ACTOR, order, person)] == [3, 11, 40]
    assert asked == [(ACTOR, 7, rbac.Action.MANAGE_MACHINES)] * 4
    monkeypatch.setattr(staff_limits, "visible_user_ids", lambda *args: None)  # whole-space staff
    assert views._may_choose(ACTOR, order, 12)


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_assigns_their_own_units_staff():
    from django.urls import reverse
    from django.utils import timezone
    from apps.inventory.models import InventoryProduct
    from apps.maintenance.models import WorkOrder
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_member_units import StaffUnitScope
    from tests.fixed_roles.helpers import staff_account

    world, lead, boss, unlimit = three("us3-assign", "inventory.maintenance", modules=("inventory", "maintenance"))
    people = {}
    for name, unit in (("mate", world.inside), ("other", world.outside)):
        people[name] = staff_account(world.space, f"us3-assign-{name}", "space_manager",
                                     email_verified_at=timezone.now())
        StaffUnitScope.objects.create(makerspace=world.space, unit=unit, membership=MakerspaceMembership.staff_tracks.get(
            makerspace=world.space, user=people[name]))
    item = InventoryProduct.objects.create(makerspace=world.space, name="Drill")
    order = WorkOrder.objects.create(makerspace=world.space, subject_type="inventory_product", product=item, title="Fix")
    url = reverse("admin-work-order-assign", args=[order.pk])

    def assign(client, person_id):
        return client.post(url, {"assignee_id": person_id}, format="json")

    other, unknown = assign(lead, people["other"].pk), assign(lead, 10**9)
    assert (other.status_code, other.json()) == (400, unknown.json())
    order.refresh_from_db()
    assert order.assignee_id is None
    assert assign(lead, people["mate"].pk).status_code == 200
    assert assign(lead, world.lead.pk).status_code == 200
    assert assign(boss, people["other"].pk).status_code == 200
    assert assign(lead, people["other"].pk).status_code == 200  # the order was theirs already
    assert assign(lead, None).status_code == 200
    unlimit()
    assert assign(lead, people["other"].pk).status_code == 200
