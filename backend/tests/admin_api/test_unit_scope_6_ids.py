"""unit-scope-wider-6 round 2 F3: where a colleague's name is hidden, the account id stays away too (decision 2344).

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from rest_framework.serializers import ModelSerializer

from apps.maintenance.incidents import serializers as incident_serializers
from apps.maintenance.incidents.models import Incident
from apps.operations.models import StocktakeSession
from apps.operations.serializers_stocktake import (
    StocktakeApplySerializer, StocktakeDetailSerializer, StocktakeSerializer,
)
from tests.admin_api.test_unit_scope_6_requests import FAR, MEMBER, NEAR, unit  # noqa: F401
from tests.admin_api.unit_scope_3_support import ACTOR, EVERY_ACTION, limits, three  # noqa: F401


@pytest.mark.parametrize("serializer", [StocktakeSerializer, StocktakeDetailSerializer, StocktakeApplySerializer])
def test_a_stocktake_shows_no_id_of_a_hidden_colleague(unit, monkeypatch, serializer):  # noqa: F811
    monkeypatch.setattr(ModelSerializer,
                        "to_representation",
                        lambda self, row: {"started_by": row.started_by_id, "approved_by": row.approved_by_id})
    context = {"request": NS(user=ACTOR)}

    def read(started, approved):
        row = StocktakeSession(pk=1, makerspace_id=7, started_by_id=started, approved_by_id=approved)
        return tuple(serializer(context=context).to_representation(row).values())
    assert read(FAR, NEAR) == (FAR, NEAR)
    context.pop("_colleagues")
    unit.narrow, unit.asked = EVERY_ACTION, 0
    assert read(FAR, NEAR) == (None, NEAR)
    assert read(ACTOR.pk, None) == (ACTOR.pk, None)
    assert read(NEAR, FAR) == (NEAR, None)
    assert unit.asked == 1  # once a page


def test_an_incident_shows_no_id_of_who_triaged_it(unit, monkeypatch):  # noqa: F811
    follow_ups = []
    monkeypatch.setattr(incident_serializers.PiiMaskingSerializerMixin, "to_representation", lambda self, row: {
        "reporter": row.reporter_id, "reporter_name": "R", "triaged_by": row.triaged_by_id, "actions": follow_ups})

    def read(triaged, reporter=None):
        row = Incident(pk=1, makerspace_id=7, title="T", triaged_by_id=triaged, reporter_id=reporter)
        return incident_serializers.IncidentSerializer(
            context={"request": NS(user=ACTOR)}).to_representation(row)["triaged_by"]
    assert read(FAR) == FAR
    unit.narrow = EVERY_ACTION
    assert [read(FAR), read(NEAR), read(ACTOR.pk), read(None, FAR)] == [None, NEAR, ACTOR.pk, None]
    assert read(MEMBER) is None  # only staff triage: this is a former colleague, not a member who reported
    follow_ups.append({"assignee": FAR})
    assert read(FAR) == FAR


@pytest.mark.django_db(transaction=True)
def test_the_ids_are_there_for_whole_space_staff_only():
    world, lead, boss, unlimit = three("usw6-ids", "loans.enabled", "safety.incidents", modules=("stocktake",))
    incident = Incident.objects.create(makerspace=world.space, title="Cut", reporter=world.boss, triaged_by=world.boss)
    count = StocktakeSession.objects.create(makerspace=world.space, started_by=world.boss, approved_by=world.lead)

    def read(client):
        accident = client.get(reverse("admin-incident-detail", kwargs={"pk": incident.pk}))
        stock = client.get(reverse("stocktake-detail", kwargs={"pk": count.pk}))
        assert (accident.status_code, stock.status_code) == (200, 200), (accident.content, stock.content)
        return (accident.json()["reporter"], accident.json()["triaged_by"],
                stock.json()["started_by"], stock.json()["approved_by"])
    boss_pk = world.boss.pk
    everything = (boss_pk, boss_pk, boss_pk, world.lead.pk)
    assert read(boss) == everything
    assert read(lead) == (None, None, None, world.lead.pk)
    unlimit()
    assert read(lead) == everything
