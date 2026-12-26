"""B01 r2 F8: a send that e-mailed nobody does not start the 12 hour wait."""
import pytest

from apps.events import attendance_confirmation as attendance
from apps.events.models_participation import EventAttendanceRound
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register

pytestmark = pytest.mark.django_db


def test_an_empty_or_undelivered_send_can_be_repeated(monkeypatch):
    monkeypatch.setattr(attendance, "feature_enabled", lambda *a: True)
    space = make_space("b01r2-wait")
    space.enabled_features = sorted({*space.enabled_features, "events.attendance_confirmation"})
    space.save(update_fields=["enabled_features"])
    event, staff = make_event(space), make_staff(space)
    assert attendance.send(event, actor=staff, kind="confirmation").recipients == 0
    register(event, make_member(space, username="late", display_name="Late"), status="registered")
    second = attendance.send(event, actor=staff, kind="confirmation")
    assert second.recipients == 1
    EventAttendanceRound.objects.filter(pk=second.pk).update(state=EventAttendanceRound.State.SENT, sent=0)
    assert attendance.send(event, actor=staff, kind="confirmation").recipients == 1
    assert attendance.last_counting_round(event) is not None
