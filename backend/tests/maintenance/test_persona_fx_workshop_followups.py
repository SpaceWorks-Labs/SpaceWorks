"""persona-fx-workshop F12: the follow-up assignee's notices. Database-free: the fan-out is captured."""

from unittest.mock import create_autospec
from datetime import date, datetime, timedelta, timezone as utc
from types import SimpleNamespace as NS

import pytest

from apps.accounts.models import User
from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_written_for import written_for
from apps.maintenance.incidents import action_notices as actions
from apps.maintenance.incidents.models import Incident, IncidentAction
from apps.makerspaces.models import Makerspace
from apps.notifications.inbox_families import display_family


def space():
    return Makerspace(pk=1, name="Lab", slug="lab", timezone="Europe/Berlin")


def capture(monkeypatch, module):
    sent = []
    monkeypatch.setattr(module, "fanout", lambda **given: sent.append(given) or NS(scheduled=True, failed_counts={}))
    monkeypatch.setattr(module, "local_link", lambda *parts: "/link")
    return sent


def action(**fields):
    incident = Incident(pk=12, makerspace=space(), status="triaged", title="Ana cut her hand", description="secret")
    return IncidentAction(**{"pk": 4, "incident": incident, "description": "Call Ana", "due_date": date(2027, 1, 5),
                             "assignee": User(pk=7, username="lee"), **fields})


def test_f12_the_assignee_gets_one_personal_notice_without_the_details(monkeypatch):
    sent = capture(monkeypatch, actions)
    actions.notify_assigned.__wrapped__(action())
    actions.notify_due.__wrapped__(action())
    assert [row["event"] for row in sent] == ["incident_action_assigned", "incident_action_due"]
    for row in sent:
        assert row["owner"].pk == 7 and row.get("staff") is None and row["rooms"] is False
        assert "#12" in row["own"]["text"] and "Jan. 5, 2027" in row["own"]["text"]
        assert row["own"]["link"] == "/link?incident=12"  # r2 F4: the incident itself, not the whole register
        assert "Ana" not in str(row["own"]) and "secret" not in str(row["own"])
    actions.notify_assigned.__wrapped__(action(due_date=None))
    assert "due" not in sent[-1]["own"]["text"]


@pytest.mark.parametrize("closed_by", [{"assignee": None}, {"done_at": datetime(2027, 1, 1, tzinfo=utc.utc)}, "closed"])
def test_f12_nobody_is_told_about_a_follow_up_that_is_not_open(monkeypatch, closed_by):
    sent = capture(monkeypatch, actions)
    row = action(**closed_by) if isinstance(closed_by, dict) else action()
    if closed_by == "closed":
        row.incident.status = "closed"
    assert actions.notify_due.__wrapped__(row) is None and not sent


def test_f12_the_reminder_is_due_at_the_start_of_the_day_before_and_a_moved_date_drops_it(monkeypatch):
    row, now = action(), datetime(2027, 1, 4, 6, tzinfo=utc.utc)
    at = actions._remind_at(row.incident.makerspace, row)
    assert at == datetime(2027, 1, 3, 23, tzinfo=utc.utc)  # midnight on 4 January in Berlin
    monkeypatch.setattr(actions, "_due_rows", lambda space, today: NS(filter=lambda pk: NS(first=lambda: row if pk == 4 else None)))
    told = []
    monkeypatch.setattr(actions, "notify_due", lambda found: told.append(found.pk))
    reminder = NS(subject="4:2027-01-05", kind="due_soon", due_at=at)
    assert actions._build(space(), reminder, now, None).event == "incident_action_due"
    actions._dispatch(space(), reminder, None, now, None)
    assert told == [4]
    row.due_date += timedelta(days=3)
    assert actions._build(space(), reminder, now, None) is None
    actions._dispatch(space(), reminder, None, now, None)
    assert told == [4]


def test_f12_the_events_are_catalogued_as_safety_notices_and_as_staff_text():
    assert {"incident_action_assigned", "incident_action_due"} <= set(FEATURE_EVENTS["maintenance"])
    assert display_family("maintenance", "incident_action_due") == "safety"
    assert written_for("requester", "maintenance.incident_action") == "staff"


def _eligible(monkeypatch, row, may_open):
    from apps.maintenance.incidents import scope
    monkeypatch.setattr(actions.rbac, "scope_notification_policy", lambda *_a, **_k: NS(
        select_related=lambda *_n: NS(filter=lambda **_f: NS(first=lambda: row))))
    monkeypatch.setattr(scope, "incidents_on", lambda _space: True)
    monkeypatch.setattr(scope, "can_triage", lambda user, incident: may_open and user.pk == 7 and incident.pk == 12)
    envelope = NS(makerspace_id=1, makerspace=row.incident.makerspace, source_id=4, audience="requester",
                  event="incident_action_due", recipient_id=7, revision=actions._version(row, "incident_action_due"))
    return actions.eligible(envelope)


def test_r2_f4_nobody_is_reminded_of_an_incident_they_can_no_longer_open(monkeypatch):
    assert _eligible(monkeypatch, action(), True) is True
    assert _eligible(monkeypatch, action(), False) is False


def test_r2_f4_a_follow_up_goes_only_to_somebody_who_can_open_the_incident(monkeypatch):
    from rest_framework.exceptions import ValidationError

    from apps.maintenance.incidents import services
    row, boss, lee, ana = action().incident, User(pk=1), User(pk=7), User(pk=8)
    made = []
    monkeypatch.setattr(services, "lock_makerspaces", create_autospec(services.lock_makerspaces, return_value=None))
    monkeypatch.setattr(services, "get_object_or_404", lambda *_a, **_k: row)
    monkeypatch.setattr(services, "require_incidents", lambda space: space)
    monkeypatch.setattr(services, "_require_person", lambda *_a: None)
    monkeypatch.setattr(services, "record", lambda *_a, **_k: None)
    monkeypatch.setattr(services, "notify_assigned", lambda _row: None)
    monkeypatch.setattr(services, "can_triage", lambda user, _incident: user.pk in (1, 7))
    monkeypatch.setattr(services, "IncidentAction", NS(objects=NS(create=lambda **given: made.append(given) or NS(pk=1))))
    add = services.add_action.__wrapped__
    for refused in (ana, User(pk=7, is_active=False)):
        with pytest.raises(ValidationError) as answer:
            add(boss, row, description="Fix", assignee=refused)
        assert str(answer.value.detail["assignee_id"]) == "Choose a member of this space."
    assert not made
    add(boss, row, description="Fix", assignee=lee)
    add(boss, row, description="Fix")
    assert [given["assignee"] for given in made] == [lee, None]
