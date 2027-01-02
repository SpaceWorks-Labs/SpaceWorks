"""unit-scope-wider-6 round 2 F4: a repair's history hides former staff and staff through an organization (2344).

The case marked `django_db` needs PostgreSQL; the other does not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.maintenance.repairs import staff_names
from tests.admin_api.test_unit_scope_6_requests import FAR, HIDDEN, MEMBER, NEAR, unit  # noqa: F401
from tests.admin_api.unit_scope_3_support import ACTOR, EVERY_ACTION, limits, three  # noqa: F401

FORMER = 15  # no staff row in this space


def test_a_step_by_somebody_without_a_staff_row_names_the_reporter_only(unit):  # noqa: F811
    def read(reporter, *actors, assigned=()):
        row = NS(reporter_id=reporter, events=NS(all=lambda: [NS(actor_id=pk) for pk in actors]),
                 assignments=NS(all=lambda: [NS(person_id=pk, contact=None) for pk in assigned]))
        data = {"reporter_name": "R", "events": [{"actor_name": str(pk)} for pk in actors]}
        staff_names.named(ACTOR, 7, [row], [data])
        return [data["reporter_name"], *(event["actor_name"] for event in data["events"])]
    assert read(MEMBER, MEMBER, FORMER) == ["R", "12", "15"]
    unit.narrow = EVERY_ACTION
    assert read(MEMBER, MEMBER, FORMER, NEAR, ACTOR.pk) == ["R", "12", HIDDEN, "4", "3"]
    assert read(FORMER, FORMER) == ["R", "15"]  # a former colleague who reported is an ordinary member (963)
    assert read(FAR, FAR, FORMER, assigned=[FORMER]) == [HIDDEN, HIDDEN, "15"]


@pytest.mark.django_db(transaction=True)
def test_the_history_of_a_repair_hides_a_former_colleague():
    from apps.maintenance.models import IssueEvent, IssueReport
    from tests.return_helpers import make_product
    from tests.rbac_f6_helpers import community_member
    world, lead, boss, unlimit = three("usw6-history", "inventory.maintenance", "inventory.repairs")
    reporter = community_member(world.space, "usw6-history-reporter").user
    former = community_member(world.space, "usw6-history-former").user
    issue = IssueReport.objects.create(
        makerspace=world.space, area="inventory", subject_type="inventory_product", product=make_product(world.space),
        source="member", title="Broken", description="Loose", reporter=reporter, reporter_name="Reporter")
    for kind, actor in (("reported", reporter), ("triaged", former)):
        IssueEvent.objects.create(issue=issue, kind=kind, actor=actor)

    def read(client):
        answer = client.get(reverse("admin-issue-detail", kwargs={"pk": issue.pk}))
        assert answer.status_code == 200, answer.content
        return {event["kind"]: event["actor_name"] == HIDDEN for event in answer.json()["events"]}
    assert read(boss) == {"reported": False, "triaged": False}
    assert read(lead) == {"reported": False, "triaged": True}
    unlimit()
    assert read(lead) == {"reported": False, "triaged": False}
