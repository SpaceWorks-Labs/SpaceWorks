"""unit-scope-wider-6 round 2 F2: the people offered for an incident's follow-up are those the save accepts (963, 2344).

The case marked `django_db` needs PostgreSQL; the other does not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.maintenance.incidents import views as incident_views, views_assignees
from apps.maintenance.incidents.models import Incident
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, three


def test_limited_staff_are_offered_the_people_of_their_unit(monkeypatch):
    people = [NS(pk=pk, is_active=True, display_name=f"P{pk}") for pk in (ACTOR.pk, 4, 9, 15)]

    class Rows(list):
        def filter(self, *args, **kwargs):
            return self
        select_related = order_by = filter
    incident = NS(makerspace=SPACE, makerspace_id=SPACE.pk, area="machines")
    monkeypatch.setattr(views_assignees, "_staff_incident", lambda actor, pk: incident)
    monkeypatch.setattr(views_assignees, "MakerspaceMembership", NS(staff_tracks=Rows(NS(user=user) for user in people)))
    monkeypatch.setattr(views_assignees.scope, "can_triage", lambda user, row: user.pk != 15)
    monkeypatch.setattr(views_assignees.scope, "opening_action", lambda actor, space_id, area: area)
    reach = {"machines": None}
    monkeypatch.setattr(incident_views, "visible_user_ids", lambda actor, space_id, action: reach[action])

    def offered():
        answer = views_assignees.IncidentAssigneeListView().get(NS(user=ACTOR), 1)
        return [row["id"] for row in answer.data["results"]]
    assert offered() == [ACTOR.pk, 4, 9]
    reach["machines"] = {ACTOR.pk, 4}
    assert offered() == [ACTOR.pk, 4]


@pytest.mark.django_db(transaction=True)
def test_whoever_is_offered_is_accepted():
    world, lead, boss, unlimit = three("usw6-people", "safety.incidents")
    incident = Incident.objects.create(makerspace=world.space, title="Cut", reporter=world.boss)

    def offered(client):
        answer = client.get(reverse("admin-incident-assignees", kwargs={"pk": incident.pk}))
        assert answer.status_code == 200, answer.content
        return {row["id"] for row in answer.json()["results"]}
    assert offered(boss) == {world.boss.pk, world.lead.pk}
    assert offered(lead) == {world.lead.pk}
    actions = reverse("admin-incident-actions", kwargs={"pk": incident.pk})
    assert lead.post(actions, {"description": "Clean", "assignee_id": world.boss.pk}, format="json").status_code == 400
    assert lead.post(actions, {"description": "Clean", "assignee_id": world.lead.pk}, format="json").status_code == 201
    unlimit()
    assert offered(lead) == {world.boss.pk, world.lead.pk}
