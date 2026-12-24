"""A mentor can raise help for a team, from a list of the teams they may help (screens-03-r2 F2)."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events import unit_scope
from apps.events.mentoring import policy
from apps.events.mentoring.models_rounds import MentorConflict
from tests.events.programme.mentoring.helpers import help_payload, led_team, setup_help
from tests.events.ticketing_helpers import account

EVENT = SimpleNamespace(pk=42, makerspace_id=3)


@pytest.mark.parametrize("allowed,answer", [(None, True), ({11, 99}, True), ({99}, False), (set(), False)])
def test_a_unit_limited_mentor_needs_someone_of_their_unit_in_the_team(monkeypatch, allowed, answer):
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *_args: allowed)
    monkeypatch.setattr(policy, "ports", lambda: SimpleNamespace(teams=SimpleNamespace(member_ids=lambda **_kw: (11, 12))))
    assert policy.may_raise(actor=object(), event=EVENT, team_id=21) is answer


def test_the_route_is_mounted():
    assert reverse("events-programme-admin-help-teams", kwargs={"pk": 5}).endswith("/admin/events/5/help-teams/")


def _names(user, event):
    client = APIClient()
    client.force_authenticate(user)
    answer = client.get(f"/api/v1/admin/events/{event.pk}/help-teams/")
    return answer.status_code, [row["name"] for row in answer.json().get("results", [])]


@pytest.mark.django_db
def test_the_list_holds_only_teams_the_mentor_may_help(settings, monkeypatch):
    space, event, _users, mentors, roles, team, adapter = setup_help(settings)
    other = led_team(event, account(f"lead-{uuid4().hex[:8]}"), "Other team")
    adapter.members[other.pk] = [other.leader_id]
    own = led_team(event, mentors[0], "Own team")
    adapter.members[own.pk] = [mentors[0].pk]
    assert _names(mentors[0], event) == (200, sorted(["Other team", team.name], key=str.casefold))
    MentorConflict.objects.create(event=event, makerspace=space, mentor=roles[0], team=other, kind="declared")
    assert _names(mentors[0], event) == (200, [team.name])
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *_args: {other.leader_id})
    assert _names(mentors[0], event) == (200, [])


@pytest.mark.django_db
def test_help_is_raised_for_a_listed_team_only(settings, monkeypatch):
    _space, event, _users, mentors, _roles, team, _adapter = setup_help(settings)
    client = APIClient()
    client.force_authenticate(mentors[0])

    def raise_help():
        body = {**help_payload(team.pk), "operation_id": str(uuid4())}
        return client.post(f"/api/v1/admin/events/{event.pk}/help/", body, format="json",
                           headers={"Idempotency-Key": body["operation_id"]}).status_code

    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *_args: set())
    assert raise_help() == 403
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *_args: None)
    assert raise_help() == 201


@pytest.mark.django_db
def test_someone_who_is_not_a_mentor_of_this_event_gets_404(settings):
    _space, event, _users, _mentors, _roles, _team, _adapter = setup_help(settings)
    assert _names(account(f"stranger-{uuid4().hex[:8]}"), event)[0] == 404
