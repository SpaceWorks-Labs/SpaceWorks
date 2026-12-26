"""Small answers a screen once read wrongly (api-contract F6 to F9)."""
from datetime import datetime, timezone
from types import SimpleNamespace

from apps.admin_api import serializers_audit, views_machine_downtime
from apps.admin_api.serializers_audit import AuditLogSerializer
from apps.audit import presentation
from apps.machines.models import MachineDowntime
from apps.payments.models import Payment
from apps.space_controls import views_announcements

from .schema import answer_problems, as_json, fixture

AT = datetime(2036, 1, 18, 9, tzinfo=timezone.utc)


def test_a_moved_space_answers_its_state_and_no_address(monkeypatch):
    answers = {}
    for state in ("paused", "archived", "moved"):
        monkeypatch.setattr(views_announcements, "public_state", lambda _slug, state=state: state)
        answers[state] = as_json(views_announcements.PublicAvailabilityView().get(None, "north-lab").data)
        assert answer_problems(views_announcements.SpacePausedStateSerializer(), answers[state]) == []
    assert answers == fixture("space-availability.json")


def test_payment_subject_fixture_lists_every_subject():
    assert sorted(fixture("payment-subjects.json")) == sorted(Payment.SubjectType.values)


def test_an_activity_link_is_a_label_and_a_path(monkeypatch):
    monkeypatch.setattr(presentation, "target_link", lambda _row: {"label": "Request 42", "path": "/m/lab/admin/requests?id=42"})
    monkeypatch.setattr(serializers_audit, "known_actors", lambda *a: SimpleNamespace(knows_staff=lambda pk: True))
    actor = SimpleNamespace(get_full_name=lambda: "Priya", get_username=lambda: "priya")
    row = SimpleNamespace(pk=1, id=1, actor_id=3, actor=actor, action="request.issued", makerspace_id=3,
                          target_type="hardware_requests.HardwareRequest", target_id="42", meta={}, created_at=AT)
    answer = {"count": 1, "next": None, "previous": None, "results": [as_json(AuditLogSerializer(row).data)]}
    assert answer == fixture("audit-log-page.json")
    assert answer_problems(AuditLogSerializer(), answer["results"][0]) == []


def test_downtime_rows_of_every_kind():
    rows = [MachineDowntime(pk=index, kind=kind, reason="Guard removed" if kind == "tagout" else "", ended_at=None if index == 1 else AT)
            for index, kind in enumerate(reversed(MachineDowntime.Kind.values), start=1)]
    for row in rows:
        row.started_at = AT
    answer = as_json(views_machine_downtime.DowntimeSerializer({
        "summary": {"days": 30, "uptime_percent": 96.2, "periods": 3, "mean_hours_to_repair": 4.5}, "periods": rows}).data)
    assert answer == fixture("machine-downtime.json")
    assert answer_problems(views_machine_downtime.DowntimeSerializer(), answer) == []
