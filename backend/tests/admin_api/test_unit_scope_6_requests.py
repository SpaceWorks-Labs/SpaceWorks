"""unit-scope-wider-6, decision 2344: the whole requests list and its detail pages hide staff of another unit.

People see their own name, members stay named (963), and so does whoever a job is assigned to.
The case marked `django_db` needs PostgreSQL; the others do not.
"""
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.maintenance.incidents import serializers as incident_serializers
from apps.maintenance.incidents.models import Incident
from apps.maintenance.repairs import staff_names as repair_names
from apps.makerspaces import colleague_names
from apps.operations.requests_hub import listing
from apps.operations.requests_hub.sources_events import EVENT_COLLABORATION
from apps.operations.requests_hub.sources_safety_ops import INCIDENT, TO_BUY, WORK_ORDER
from apps.operations.requests_hub.sources_work import REPAIR, STOCKTAKE
from apps.procurement import staff_names as buying_names
from apps.procurement.models import ToBuyItem, ToBuyReceipt
from tests.admin_api.unit_scope_3_support import A, ACTOR, EVERY_ACTION, SPACE, limits, three  # noqa: F401

NEAR, FAR, MEMBER = 4, 9, 12  # MEMBER: of another unit, and not staff
HIDDEN = "A colleague"


@pytest.fixture
def unit(limits, monkeypatch):  # noqa: F811
    limits.asked = 0

    def visible(actor, space_id, action):
        limits.asked += 1
        return {NEAR} if action in limits.narrow else None
    monkeypatch.setattr(colleague_names, "visible_user_ids", visible)
    monkeypatch.setattr(colleague_names, "_staff_ids", lambda space_id: {ACTOR.pk, NEAR, FAR})
    return limits


def _user(pk):
    return User(pk=pk, username=f"user{pk}")


class Waiting(list):
    count = list.__len__

    def order_by(self, *fields):
        return self


SOURCES = {
    "work_order": (WORK_ORDER, lambda pk, assigned: dict(
        status="open", priority="", due_on=None, created_by=_user(pk), assignee=assigned and _user(assigned))),
    "repair": (REPAIR, lambda pk, assigned: dict(
        state="reported", reporter=_user(pk), assignments=NS(all=lambda: [NS(
            person_id=assigned, person=_user(assigned))] if assigned else []))),
    "incident": (INCIDENT, lambda pk, assigned: dict(status="reported", severity="low", reporter=_user(pk))),
    "to_buy": (TO_BUY, lambda pk, assigned: dict(status="requested", created_by=_user(pk))),
    "stocktake": (STOCKTAKE, lambda pk, assigned: dict(
        status="completed", started_at=timezone.now(), started_by=_user(pk))),
    "collaboration": (EVENT_COLLABORATION, lambda pk, assigned: dict(
        status="invited", event_id=5, event=NS(title="Fair", starts_at=timezone.now()), invited_by=_user(pk))),
}


def _rows(kind, *people, assigned=None):
    return Waiting(NS(pk=pk, title="T", name="T", created_at=timezone.now(), **SOURCES[kind][1](pk, assigned))
                   for pk in people)


def _list(kind, rows, monkeypatch):
    seen = []

    def through(source, queryset, params, actor, now, nameable):
        seen.append(nameable)
        return queryset
    monkeypatch.setattr(listing, "filtered", through)
    source, found = replace(SOURCES[kind][0], queryset=lambda actor, space, now: rows), []
    listing._collect(source, ACTOR, SPACE, listing.HubParams({}, [source.key]), 0, timezone.now(), False, found)
    return found, seen[0]


@pytest.mark.parametrize("kind", SOURCES)
def test_the_requests_list_hides_staff_of_another_unit(unit, monkeypatch, kind):
    rows = _rows(kind, ACTOR.pk, NEAR, FAR)
    known = [{"id": pk, "name": f"user{pk}"} for pk in (ACTOR.pk, NEAR, FAR)]
    found, nameable = _list(kind, rows, monkeypatch)
    assert [row["requester"] for row in found] == known and not nameable
    unit.narrow, unit.asked = EVERY_ACTION, 0
    found, nameable = _list(kind, rows, monkeypatch)
    assert [row["requester"] for row in found] == [*known[:2], {"id": None, "name": HIDDEN}]
    assert unit.asked == 1 and nameable  # and a search by person finds no hidden name


@pytest.mark.parametrize("kind", ["repair", "incident"])
def test_a_member_who_reported_stays_named(unit, monkeypatch, kind):
    unit.narrow = EVERY_ACTION
    found, _nameable = _list(kind, _rows(kind, MEMBER), monkeypatch)
    assert found[0]["requester"]["name"] == f"user{MEMBER}"


@pytest.mark.parametrize("kind", ["work_order", "repair"])
def test_whoever_the_job_is_assigned_to_stays_named(unit, monkeypatch, kind):
    unit.narrow = EVERY_ACTION
    monkeypatch.setattr(colleague_names, "_staff_ids", lambda space_id: {ACTOR.pk, NEAR, FAR, 8})
    found, _nameable = _list(kind, _rows(kind, FAR, 8, assigned=FAR), monkeypatch)
    assert [(row["requester"]["name"], row["assignee"]["name"]) for row in found] == [
        (f"user{FAR}", f"user{FAR}"), (HIDDEN, f"user{FAR}")]


def test_a_filter_by_person_finds_no_hidden_name(unit):
    unit.narrow = {A.EDIT_INVENTORY}
    staff = colleague_names.Colleagues(ACTOR, 7, (A.EDIT_INVENTORY,))
    mixed = colleague_names.Colleagues(ACTOR, 7, (A.EDIT_INVENTORY,), members_named=True)
    assert staff.q("who_id").children == [("who_id__in", {ACTOR.pk, NEAR})]
    assert not staff.knows(MEMBER) and mixed.knows(MEMBER) and not mixed.knows(FAR) and staff.knows(None)
    assert mixed.q("who_id").negated and "{9}" in str(mixed.q("who_id"))

    class Asked:
        def filter(self, *conditions, **fields):
            self.condition = conditions[0]
            return self
    rows = Asked()
    listing.filtered(TO_BUY, rows, listing.HubParams({"requester": str(FAR)}, ["to_buy_proposal"]), ACTOR,
                     timezone.now(), staff.q("created_by_id"))
    assert ("created_by_id__in", {ACTOR.pk, NEAR}) in rows.condition.children


def test_a_repair_page_hides_staff_of_another_unit(unit):
    def issue(reporter, *actors, assigned=()):
        return NS(reporter_id=reporter, events=NS(all=lambda: [NS(actor_id=pk) for pk in actors]),
                  assignments=NS(all=lambda: [NS(person_id=None, contact=NS(person_id=pk)) for pk in assigned]))

    def read(row):
        data = {"reporter_name": "R", "reporter_email": "r@example.test",
                "events": [{"actor_name": f"E{event.actor_id}"} for event in row.events.all()]}
        repair_names.named(ACTOR, 7, [row], [data])
        return data["reporter_name"], data["reporter_email"], [event["actor_name"] for event in data["events"]]
    mail = "r@example.test"
    assert read(issue(FAR, FAR, None)) == ("R", mail, ["E9", "ENone"])
    unit.narrow = EVERY_ACTION
    assert read(issue(FAR, ACTOR.pk, FAR, None)) == (HIDDEN, "", ["E3", HIDDEN, "ENone"])
    assert read(issue(MEMBER, NEAR, MEMBER)) == ("R", mail, ["E4", "E12"])
    assert read(issue(FAR, FAR, assigned=[FAR])) == ("R", mail, ["E9"])
    listed = [{"reporter_name": "R"}]  # the queue has no events and no address
    assert repair_names.named(ACTOR, 7, [issue(FAR)], listed) == [{"reporter_name": HIDDEN}]


def test_an_incident_page_hides_staff_of_another_unit(unit, monkeypatch):
    follow_ups = []
    monkeypatch.setattr(incident_serializers.PiiMaskingSerializerMixin, "to_representation",
                        lambda self, row: {"reporter": row.reporter_id, "reporter_name": "R", "actions": follow_ups})

    def read(reporter):
        row = Incident(pk=1, makerspace_id=7, title="T", reporter_id=reporter)
        data = incident_serializers.IncidentSerializer(context={"request": NS(user=ACTOR)}).to_representation(row)
        return data["reporter"], data["reporter_name"]
    assert read(FAR) == (FAR, "R")
    unit.narrow = EVERY_ACTION
    assert [read(FAR), read(NEAR), read(MEMBER)] == [(None, HIDDEN), (NEAR, "R"), (MEMBER, "R")]
    follow_ups.append({"assignee": FAR})
    assert read(FAR) == (FAR, "R")


@pytest.mark.parametrize("kind, action", [("hardware", A.EDIT_INVENTORY), ("printing", A.MANAGE_PRINTING)])
def test_a_to_buy_item_hides_staff_of_another_unit(unit, kind, action):
    item = ToBuyItem(pk=1, makerspace_id=7, kind=kind, created_by=_user(FAR), purchaser=_user(NEAR))
    receipt = ToBuyReceipt(pk=1, to_buy_item=item, uploaded_by=_user(FAR))

    def read():
        context = {"request": NS(user=ACTOR)}
        data = {"created_by": FAR, "created_by_username": "user9", "purchaser": NEAR, "purchaser_username": "user4"}
        buying_names.named(context, item, item, data, buying_names.ITEM_PEOPLE)
        paper = buying_names.named(context, item, receipt, {"uploaded_by": FAR, "uploaded_by_username": "user9"},
                                   buying_names.RECEIPT_PEOPLE)
        known = buying_names.colleagues(ACTOR, item, {})
        return list(data.values()), list(paper.values()), [
            buying_names.username(known, person) for person in (item.created_by, item.purchaser, None)]
    assert read() == ([FAR, "user9", NEAR, "user4"], [FAR, "user9"], ["user9", "user4", ""])
    unit.narrow = {action}
    assert read() == ([None, HIDDEN, NEAR, "user4"], [None, HIDDEN], [HIDDEN, "user4", ""])


@pytest.mark.django_db(transaction=True)
def test_the_list_and_its_pages_name_the_colleague_to_whole_space_staff_only():
    from apps.maintenance.models import IssueReport
    from tests.return_helpers import make_product
    world, lead, boss, unlimit = three("usw6-hub", "inventory.repairs", "inventory.to_buy", "safety.incidents",
                                       modules=("procurement", "staff_admin", "maintenance"))
    issue = IssueReport.objects.create(
        makerspace=world.space, area="inventory", subject_type="inventory_product", product=make_product(world.space),
        source="staff", title="Broken", description="Loose", reporter=world.boss, reporter_name="Boss Name",
        reporter_email="boss@example.test")
    incident = Incident.objects.create(makerspace=world.space, title="Cut", reporter=world.boss)
    item = ToBuyItem.objects.create(makerspace=world.space, kind="hardware", name="Glue", quantity=1,
                                    created_by=world.boss)

    def read(client):
        def get(url, **query):
            response = client.get(url, query)
            assert response.status_code == 200, response.content
            return response.json()
        hub = {row["type"]: row["requester"]["id"] for row in get(
            world.url("operations-requests-hub"), type="repair,incident_triage,to_buy_proposal")["results"]}
        found = get(world.url("operations-requests-hub"), type="to_buy_proposal", requester=world.boss.pk)["count"]
        repair = get(reverse("admin-issue-detail", kwargs={"pk": issue.pk}))
        buying = get(reverse("procurement:to-buy-detail", kwargs={"pk": item.pk}))
        accident = get(reverse("admin-incident-detail", kwargs={"pk": incident.pk}))
        queue = get(world.url("admin-issues"))["results"][0]["reporter_name"]
        return hub, found, (queue == HIDDEN, repair["reporter_name"] == HIDDEN, repair["reporter_email"]), \
            (buying["created_by"], buying["created_by_username"]), accident["reporter"]
    kinds, boss_pk = ("repair", "incident_triage", "to_buy_proposal"), world.boss.pk
    everything = (dict.fromkeys(kinds, boss_pk), 1, (False, False, "boss@example.test"),
                  (boss_pk, world.boss.username), boss_pk)
    assert read(boss) == everything
    assert read(lead) == (dict.fromkeys(kinds), 0, (True, True, ""), (None, HIDDEN), None)
    unlimit()
    assert read(lead) == everything
