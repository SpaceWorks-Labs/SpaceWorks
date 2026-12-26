"""screens-05 F14: the attendance reply names the event's clock."""
from types import SimpleNamespace

from apps.events.models_participation import EventParticipationSettings
from apps.events.views_participation import AttendanceMemberView


def test_attendance_reply_names_the_zone(monkeypatch):
    monkeypatch.setattr(EventParticipationSettings, "for_event",
                        classmethod(lambda cls, event: SimpleNamespace(attendance_free_on_no=False)))
    event = SimpleNamespace(pk=5, title="Build Weekend", starts_at="2026-12-01T03:30:00Z", timezone_name="Asia/Kolkata")
    reply = SimpleNamespace(event=event, registration=SimpleNamespace(status="registered"), registration_id=3, answer="", note="", replied_at=None, effect="")
    assert AttendanceMemberView().project_admitted(reply)["timezone_name"] == "Asia/Kolkata"
