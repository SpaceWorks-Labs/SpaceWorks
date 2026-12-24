"""B04-r3 F1: one ineligible team leaves its own request out; everyone else's queue and notices still work."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.events.contributions.errors import ProgrammeError
from apps.events.mentoring import notifications, policy
from apps.events.mentoring.help_facts import HelpFacts


def _refuse_team_two(**kwargs):
    if kwargs["row"].team_id == 2:
        raise ProgrammeError("team_ineligible", "The team needs a complete eligible roster.")
    return True


def _row(team_id):
    return SimpleNamespace(team_id=team_id, raised_by_id=1, exclusive_until=None,
                           type=SimpleNamespace(skill_tags=[]))


def test_the_queue_leaves_out_only_the_ineligible_team(monkeypatch):
    monkeypatch.setattr(policy, "request_eligible", _refuse_team_two)
    facts = HelpFacts(actor=object(), event=object())
    facts.__dict__["mentor"] = (object(), object())
    assert [facts.eligible(_row(1)), facts.eligible(_row(2))] == [True, False]


def test_the_mentor_notice_for_an_ineligible_team_has_no_recipients(monkeypatch):
    monkeypatch.setattr(policy, "request_eligible", _refuse_team_two)
    monkeypatch.setattr(policy, "mentor_for", lambda *args, **kwargs: (object(), object()))
    roles = SimpleNamespace(select_related=lambda *args: [SimpleNamespace(pk=1, member=object(), member_id=9)])
    monkeypatch.setattr(notifications, "EventRoleAssignment", SimpleNamespace(objects=Mock(filter=lambda **kw: roles)))
    assert notifications.recipients(_row(2), object()) == ()
    assert notifications.recipients(_row(1), object()) == (9,)


def test_another_kind_of_failure_is_not_hidden(monkeypatch):
    monkeypatch.setattr(policy, "request_eligible",
                        Mock(side_effect=ProgrammeError("programme_dependency_unavailable", "Down.", status=503)))
    with pytest.raises(ProgrammeError):
        policy.listed_eligible(row=_row(1))
