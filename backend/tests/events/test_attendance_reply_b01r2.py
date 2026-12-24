"""B01 r2 F9: only a released place makes an attendance answer final (no database)."""
import inspect
from types import SimpleNamespace

import pytest

from apps.events import attendance_confirmation as attendance, notices_r2_l21a
from apps.events.hackathons.admission_errors import ProgrammeError


def _reply(monkeypatch, effect, previous, answer):
    row = SimpleNamespace(effect=effect, answer=previous, note="", replied_at=None, save=lambda: None)
    sent = []
    registration = SimpleNamespace(pk=3, member_id=8, status="registered",
                                   event=SimpleNamespace(pk=1, makerspace=None, ends_at=attendance.timezone.now().replace(year=2999)))
    monkeypatch.setattr(attendance, "require_feature", lambda event: None)
    monkeypatch.setattr(attendance, "EventAttendanceReply", SimpleNamespace(
        Effect=attendance.EventAttendanceReply.Effect, Answer=attendance.EventAttendanceReply.Answer,
        objects=SimpleNamespace(select_for_update=lambda: SimpleNamespace(
            filter=lambda **kw: SimpleNamespace(first=lambda: row)))))
    monkeypatch.setattr(attendance, "EventRegistration", SimpleNamespace(
        Status=attendance.EventRegistration.Status,
        objects=SimpleNamespace(get=lambda **kw: registration)))
    monkeypatch.setattr(attendance, "EventParticipationSettings", SimpleNamespace(
        for_event=lambda event: SimpleNamespace(attendance_free_on_no=True)))
    monkeypatch.setattr(attendance, "_multi_ticket_order", lambda locked: True)
    monkeypatch.setattr(attendance.audit, "record", lambda *a, **kw: None)
    monkeypatch.setattr(notices_r2_l21a, "reply_notice", sent.append)
    inspect.unwrap(attendance.reply)(registration, actor=SimpleNamespace(pk=8), answer=answer)
    return row, sent


@pytest.mark.parametrize(("effect", "previous", "answer", "after", "notices"), [
    ("none", "", "no", "left_to_staff", 1), ("left_to_staff", "no", "yes", "none", 0),
    ("left_to_staff", "no", "no", "left_to_staff", 0)])
def test_a_group_booking_can_change_its_answer(monkeypatch, effect, previous, answer, after, notices):
    row, sent = _reply(monkeypatch, effect, previous, answer)
    assert (row.answer, row.effect, len(sent)) == (answer, after, notices)


@pytest.mark.parametrize("effect", ["released", "due_case"])
def test_a_released_place_stays_final(monkeypatch, effect):
    with pytest.raises(ProgrammeError) as refused:
        _reply(monkeypatch, effect, "no", "yes")
    assert refused.value.detail["code"] == "attendance_final"
