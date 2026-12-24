"""unit-scope-wider-1 F1 F2: staff limited to one unit command, choose and see only their unit's team members."""
from types import SimpleNamespace

import pytest
from django.http import Http404
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.events import unit_scope
from apps.events.judging import round_settings
from apps.events.models import EventRoleAssignment
from tests.events.checkin_helpers import client_for
from tests.events.test_unit_scope_1 import World

ROLE = "events-programme-admin-roles-"


def test_a_limited_organiser_seats_only_their_units_judges(monkeypatch):
    asked = []

    def require(actor, makerspace_id, user_id):
        asked.append(user_id)
        if user_id == 30:
            raise NotFound()

    monkeypatch.setattr(unit_scope, "require", require)
    judge = lambda seat, member: SimpleNamespace(role_assignment_id=seat, member_id=member)  # noqa: E731
    actor, event = SimpleNamespace(pk=1), SimpleNamespace(makerspace_id=9)
    round_settings.require_unit_judges(actor, event, [judge(11, 1), judge(12, 20), judge(13, 30)], {13})
    assert asked == [20], "yourself and judges who already sit there are not asked about"
    with pytest.raises(NotFound):
        round_settings.require_unit_judges(actor, event, [judge(13, 30)], set())


@pytest.fixture
def team():
    world = World("wider-1-team")
    world.role = {name: EventRoleAssignment.objects.create(
        event=world.event, makerspace=world.space, member=user, role=role, state="approved", approved_by=world.boss)
        for name, user, role in (("near", world.near, "judge"), ("far", world.far, "judge"),
                                 ("mentor", world.far, "mentor"))}
    return world


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["complete", "reject", "reopen-answers", "reconfirm", "requirement-overrides",
                                  "requirement-completions", "admit"])
def test_commands_on_another_units_role_answer_like_a_missing_one(team, name):
    def post(actor, who):
        url = reverse(ROLE + name, kwargs={"pk": team.event.pk, "assignment_id": team.role[who].pk})
        return client_for(actor).post(url, {}, format="json").status_code
    assert post(team.lead, "far") == 404
    assert post(team.lead, "near") == 400 and post(team.boss, "far") == 400  # reached: the empty body is refused
    team.role["far"].refresh_from_db()
    assert team.role["far"].state == "approved"


@pytest.mark.django_db
def test_a_role_is_not_given_to_someone_of_another_unit(team):
    url = reverse(ROLE + "list", kwargs={"pk": team.event.pk})
    key = "2f0f8f1e-7a53-4a0e-9d0e-0a7d0f0c0001"
    body = {"operation_id": key, "expected_version": 0, "member_id": team.far.pk, "role": "volunteer"}
    sent = client_for(team.lead).post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert sent.status_code == 404, sent.data
    assert not EventRoleAssignment.objects.filter(event=team.event, member=team.far, role="volunteer").exists()


@pytest.mark.django_db
def test_a_panel_takes_only_the_units_judges_but_keeps_those_already_seated(team):
    far = SimpleNamespace(role_assignment_id=team.role["far"].pk, member_id=team.far.pk)
    near = SimpleNamespace(role_assignment_id=team.role["near"].pk, member_id=team.near.pk)
    round_settings.require_unit_judges(team.lead, team.event, [near], set())
    round_settings.require_unit_judges(team.boss, team.event, [near, far], set())
    round_settings.require_unit_judges(team.lead, team.event, [near, far], {far.role_assignment_id})
    with pytest.raises((Http404, NotFound)):
        round_settings.require_unit_judges(team.lead, team.event, [near, far], set())
