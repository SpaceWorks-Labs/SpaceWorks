"""unit-scope-wider-3 review W1-W3 (lane wider-5): the count plan and pre-ticked technicians are the whole
space's (decision 2297), and a unit-limited recorder chooses only their own unit's people (963)."""
import pytest
from django.urls import reverse

from apps.maintenance.models import TechnicianContact, TechnicianDefault
from apps.operations.models_stocktake_discipline import StocktakeSchedule
from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _world(slug, *modules):
    world = World(slug)
    world.space.enabled_modules = sorted({*world.space.enabled_modules, *modules})
    world.space.enabled_features = sorted({*world.space.enabled_features, "stocktake.discipline", "safety.incidents"})
    world.space.save(update_fields=["enabled_modules", "enabled_features"])
    return world


def test_limited_staff_change_no_count_schedule():
    world = _world("w5-w1", "stocktake")
    body = {"name": "Shelves", "interval_days": 30, "next_due": "2027-01-01"}
    lead, boss = authenticated_client(world.lead), authenticated_client(world.boss)
    assert lead.post(world.url("stocktake-schedules"), body, format="json").status_code == 403
    made = boss.post(world.url("stocktake-schedules"), body, format="json")
    assert made.status_code == 201
    detail = reverse("stocktake-schedule-detail", args=[world.space.pk, made.data["id"]])
    assert lead.patch(detail, {"is_active": False}, format="json").status_code == 403
    assert lead.delete(detail).status_code == 403
    assert StocktakeSchedule.objects.get(pk=made.data["id"]).is_active


def test_limited_staff_change_no_pre_ticked_technician():
    world = _world("w5-w2", "maintenance")
    contact = TechnicianContact.objects.create(
        makerspace=world.space, kind=TechnicianContact.Kind.IN_HOUSE, person=world.near.user, name="near",
        email="near@example.test", channels=["email"])
    response = authenticated_client(world.lead).post(
        world.url("admin-technician-defaults"), {"area": "machines", "contact_id": contact.pk}, format="json")
    assert response.status_code == 403
    assert not TechnicianDefault.objects.exists()


def test_a_limited_recorder_names_only_their_own_people():
    world = _world("w5-w3", "maintenance")
    lead = authenticated_client(world.lead)

    def record(person_id):
        return lead.post(world.url("admin-incidents"), {
            "title": "Cut", "description": "Small cut", "area": "other", "involved_user_id": person_id}, format="json")

    far, stranger = record(world.far.user.pk), record(10**9)
    assert (far.status_code, far.data) == (stranger.status_code, stranger.data)
    assert far.status_code == 400
    assert record(world.near.user.pk).status_code == 201
