"""unit-scope-wider-6 F5 (decision 2304): four lists say "A colleague" for staff of another unit.

The case marked `django_db` needs PostgreSQL; the others do not.
"""
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.admin_api import views_machines_actions
from apps.machines.models import MachineErrorLog, MachineUsageEntry
from apps.machines.serializers import MachineErrorLogSerializer, MachineUsageEntrySerializer
from apps.makerspaces import colleague_names
from apps.operations import views_saved_views
from apps.operations.models_saved_views import SavedView
from apps.operations.requests_hub import listing
from apps.operations.requests_hub.sources_people import CARD_DESIGN
from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, limits, three  # noqa: F401

NEAR, FAR = 4, 9
PEOPLE = [ACTOR.pk, NEAR, FAR]
HIDDEN = "A colleague"


@pytest.fixture
def unit(limits, monkeypatch):  # noqa: F811
    """`narrow` = the actions for which the actor knows NEAR only; `asked` = how often that was looked up."""
    limits.asked = 0

    def visible(actor, space_id, action):
        assert (actor, space_id) == (ACTOR, 7)
        limits.asked += 1
        return {NEAR} if action in limits.narrow else None
    monkeypatch.setattr(colleague_names, "visible_user_ids", visible)
    return limits


def _user(pk):
    return User(pk=pk, username=f"user{pk}")


@pytest.mark.parametrize("model, serializer", [(MachineErrorLog, MachineErrorLogSerializer),
                                               (MachineUsageEntry, MachineUsageEntrySerializer)])
def test_a_machine_log_names_no_colleague_of_another_unit(unit, model, serializer):
    page = [model(pk=pk, logged_by=_user(pk)) for pk in PEOPLE] + [model(pk=1)]

    def names():
        data = views_machines_actions._logged_by(NS(user=ACTOR), NS(makerspace_id=7), page, serializer)
        return [row["logged_by_username"] for row in data]
    assert names() == ["user3", "user4", "user9", None]
    unit.narrow = {A.MANAGE_MACHINES}
    unit.asked = 0
    assert names() == ["user3", "user4", HIDDEN, None]
    assert unit.asked == 1  # once a page, not once a row


class Waiting(list):
    count = list.__len__

    def order_by(self, *fields):
        return self


def test_the_requests_list_names_no_colleague_of_another_unit(unit):
    designs = Waiting(NS(pk=pk, name="Card", status="pending_approval", event_id=None, domain="member_cards",
                         hub_created_at=timezone.now(), pending_asks=[NS(requested_by=_user(pk))]) for pk in PEOPLE)
    designs.append(NS(pk=1, name="Card", status="pending_approval", event_id=None, domain="member_cards",
                      hub_created_at=timezone.now(), pending_asks=[]))
    source = replace(CARD_DESIGN, queryset=lambda actor, space, now: designs)

    def requesters():
        found = []
        listing._collect(source, ACTOR, SPACE, listing.HubParams({}, ["card_design"]), 0, timezone.now(), False, found)
        return [row["requester"] for row in found]
    known = [{"id": pk, "name": f"user{pk}"} for pk in PEOPLE]
    assert requesters() == [*known, None]
    unit.narrow = {A.APPROVE_CARD_DESIGNS}
    unit.asked = 0
    assert requesters() == [*known[:2], {"id": None, "name": HIDDEN}, None]
    assert unit.asked == 1


def test_a_shared_view_names_no_colleague_of_another_unit(unit):
    rows = [SavedView(pk=pk, makerspace=SPACE, owner=_user(pk), name="V", entity="inventory", shared=True)
            for pk in PEOPLE]

    def owners():
        return [(row["owner"], row["owner_username"])
                for row in views_saved_views.views_data(ACTOR, SPACE, "inventory", rows)]
    known = [(pk, f"user{pk}") for pk in PEOPLE]
    assert owners() == known
    unit.narrow = {A.VIEW_INVENTORY}
    unit.asked = 0
    assert owners() == [*known[:2], (None, HIDDEN)]  # the caller's own name stays: the screen finds own views by it
    assert unit.asked == 1


@pytest.mark.django_db(transaction=True)
def test_the_lists_name_the_colleague_to_whole_space_staff_only():
    from apps.card_designs.models import CardDesign, CardDesignApproval
    from apps.machines.models import Machine, MachineType
    world, lead, boss, unlimit = three("usw6-names", "membership.cards", modules=("machines", "staff_admin"))
    kind = MachineType.objects.create(makerspace=world.space, name="Mill", slug="usw6-mill")
    machine = Machine.objects.create(makerspace=world.space, machine_type=kind, name="Mill 1")
    for person in (world.boss, world.lead):
        MachineErrorLog.objects.create(machine=machine, severity="error", message="Stuck", logged_by=person)
        MachineUsageEntry.objects.create(machine=machine, hours=1, logged_by=person)
        SavedView.objects.create(makerspace=world.space, owner=person, name="V", entity="inventory", shared=True)
    design = CardDesign.objects.filter(makerspace=world.space, domain="member_cards").first() or CardDesign(
        makerspace=world.space, domain="member_cards", document={})
    design.status = "pending_approval"
    design.save()
    CardDesignApproval.objects.create(design=design, revision=design.revision, requested_by=world.boss)
    shared = SavedView.objects.get(owner=world.boss)

    def read(client):
        def rows(url, **query):
            response = client.get(url, query)
            assert response.status_code == 200, response.content
            return response.json()
        logs = [{row["logged_by_username"] for row in rows(url)["results"]} for url in (
            reverse("admin-machine-error-logs", kwargs={"pk": machine.pk}),
            reverse("admin-machine-usage", kwargs={"pk": machine.pk}))]
        views = {row["owner_username"] for row in rows(world.url("admin-saved-views"), entity="inventory")["results"]}
        one = rows(world.url("admin-saved-view-detail", pk=shared.pk))
        hub = rows(world.url("operations-requests-hub"), type="card_design")["results"]
        return logs, views, (one["owner"], one["owner_username"]), [row["requester"]["id"] for row in hub]
    both = {world.boss.username, world.lead.username}
    everything = ([both, both], both, (world.boss.pk, world.boss.username), [world.boss.pk])
    assert read(boss) == everything
    limited = {HIDDEN, world.lead.username}
    assert read(lead) == ([limited, limited], limited, (None, HIDDEN), [None])
    unlimit()
    assert read(lead) == everything
