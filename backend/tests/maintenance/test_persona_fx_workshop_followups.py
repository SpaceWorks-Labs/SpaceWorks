"""persona-fx-workshop F12: the follow-up assignee's notices. Database-free: the fan-out is captured."""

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
        assert "#12" in row["own"]["text"] and "2027-01-05" in row["own"]["text"]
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
