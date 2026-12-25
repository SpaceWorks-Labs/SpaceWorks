"""unit-scope-wider-5 F4 (decision 2297): a unit-limited manager names and changes only their own unit's people."""
import pytest
from django.urls import reverse

from apps.accounts.pii_presentation import MASK
from apps.maintenance.models import TechnicianContact
from tests.admin_api.test_member_scope_b15 import World
from tests.maintenance.l16_helpers import switch
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def _entry(world, person, name):
    return TechnicianContact.objects.create(
        makerspace=world.space, kind=TechnicianContact.Kind.IN_HOUSE, person=person, name=name,
        email=f"{name}@example.test", phone="9876543210", channels=["email"])


def test_the_directory_names_an_outside_technician_without_contact_details_or_changes():
    world = World("w5-f4")
    switch(world.space, on=("machines.maintenance", "machines.repairs"))
    near, far = _entry(world, world.near.user, "near"), _entry(world, world.far.user, "far")
    lead = authenticated_client(world.lead)
    listed = lead.get(world.url("admin-technicians"))
    assert listed.status_code == 200, listed.data  # a switched-off surface says so
    rows = {row["id"]: row for row in listed.data}
    assert (rows[near.pk]["email"], rows[near.pk]["outside_my_unit"]) == ("near@example.test", False)
    assert (rows[far.pk]["email"], rows[far.pk]["phone"], rows[far.pk]["outside_my_unit"]) == (MASK, MASK, True)
    detail = reverse("admin-technician-detail", args=[far.pk])
    assert lead.patch(detail, {"email": "me@example.test"}, format="json").status_code == 404
    assert lead.delete(detail).status_code == 404
    assert lead.post(reverse("admin-technician-opt-in-link", args=[far.pk])).status_code == 404
    assert lead.post(reverse("admin-technician-consent", args=[far.pk]), {"channel": "sms"}).status_code == 404
    far.refresh_from_db()
    assert (far.email, far.is_archived) == ("far@example.test", False)


def test_a_person_outside_the_unit_is_refused_like_a_stranger_and_not_offered():
    world = World("w5-f4b")
    switch(world.space, on=("machines.maintenance", "machines.repairs"))
    lead = authenticated_client(world.lead)

    def add(person_id):
        response = lead.post(world.url("admin-technicians"), {"person_id": person_id}, format="json")
        return response.status_code, response.data

    assert add(world.boss.pk) == add(10**9)
    assert add(world.boss.pk)[0] == 400
    offered = {row["person_id"] for row in lead.get(world.url("admin-technician-candidates")).data}
    assert world.boss.pk not in offered
