"""backend-B21 F6 and F8: who may read the names on an incident and in a repair issue's history."""
from types import SimpleNamespace

import pytest

from apps.accounts import pii_presentation
from apps.maintenance.incidents.models import Incident, IncidentAction
from apps.maintenance.incidents.serializers import IncidentActionSerializer, IncidentSerializer
from apps.maintenance.repairs.models_issues import IssueReport
from apps.maintenance.repairs.models_records import IssueEvent
from apps.maintenance.repairs.serializers_issues import IssueEventSerializer, IssueReportListSerializer


def _read(monkeypatch, *, superadmin, window):
    monkeypatch.setattr(pii_presentation, "is_platform_superadmin", lambda viewer: superadmin)
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda viewer, space, subject=None: window)
    person = SimpleNamespace(display_name="Asha Rao")
    row = Incident(pk=1, makerspace_id=4, title="Cut finger", involved_note="Visitor Ben")
    row._prefetched_objects_cache = {"actions": IncidentAction.objects.none()}
    monkeypatch.setattr(Incident, "reporter", person)
    return IncidentSerializer(row, context={"request": SimpleNamespace(user=object())}).data


def test_a_superadmin_without_a_window_sees_no_name_on_an_incident(monkeypatch):
    data = _read(monkeypatch, superadmin=True, window=False)
    assert {data["reporter_name"], data["involved_name"], data["involved_note"]} == {pii_presentation.MASK}
    assert data["pii_masked"] is True and data["title"] == "Cut finger"


@pytest.mark.parametrize(("superadmin", "window"), [(True, True), (False, False)])
def test_an_open_window_or_the_spaces_own_staff_see_the_names(monkeypatch, superadmin, window):
    data = _read(monkeypatch, superadmin=superadmin, window=window)
    assert (data["reporter_name"], data["involved_note"]) == ("Asha Rao", "Visitor Ben")
    assert "pii_masked" not in data


@pytest.mark.parametrize(("manages", "actor_id", "expected"), [
    (False, 9, "Asha"), (True, 9, "Asha Rao"), (False, 10, "Asha Rao")])
def test_history_shows_a_technician_only_the_reporters_first_name(manages, actor_id, expected):
    issue = SimpleNamespace(pk=5, reporter_id=9)
    row = SimpleNamespace(issue=issue, actor_id=actor_id, actor=SimpleNamespace(display_name="Asha Rao", first_name=""))
    serializer = IssueEventSerializer(context={"_manages": {5: manages}})
    assert serializer.get_actor_name(row) == expected


@pytest.mark.parametrize(("window", "name"), [(False, pii_presentation.MASK), (True, "Asha Rao")])
def test_the_names_beside_the_masked_ones_follow_the_same_window(monkeypatch, window, name):
    """r2 F7: the history, the assignees and an incident's action held the name the header masked."""
    monkeypatch.setattr(pii_presentation, "is_platform_superadmin", lambda viewer: True)
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda viewer, space, subject=None: window)
    person = SimpleNamespace(display_name="Asha Rao", first_name="")
    context = {"request": SimpleNamespace(user=object()), "_manages": {5: True}}
    issue = IssueReport(pk=5, makerspace_id=4, title="Saw")
    monkeypatch.setattr(IssueEvent, "actor", person)
    monkeypatch.setattr(IncidentAction, "assignee", person)
    monkeypatch.setattr(IssueReportListSerializer, "get_assignees", lambda _self, _row: [{"id": 1, "name": "Asha Rao"}])
    for skipped in ("get_subject_id", "get_subject_label", "get_reporter_name"):
        monkeypatch.setattr(IssueReportListSerializer, skipped, lambda _self, _row: "")
    assert IssueEventSerializer(IssueEvent(pk=1, issue=issue), context=context).data["actor_name"] == name
    assert IssueReportListSerializer(issue, context=context).data["assignees"][0]["name"] == name
    action = IncidentAction(pk=1, incident=Incident(pk=1, makerspace_id=4))
    assert IncidentActionSerializer(action, context=context).data["assignee_name"] == name
