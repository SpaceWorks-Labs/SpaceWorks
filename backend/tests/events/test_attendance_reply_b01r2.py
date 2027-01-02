"""B01 r2 F9: only a released place makes an attendance answer final (no database)."""
import inspect
from types import SimpleNamespace

import pytest

from apps.events import attendance_confirmation as attendance, notices_r2_l21a
from apps.events.hackathons.admission_errors import ProgrammeError


def _reply(monkeypatch, effect, previous, answer, status="registered"):
    row = SimpleNamespace(effect=effect, answer=previous, note="", replied_at=None, save=lambda: None)
    sent = []
    registration = SimpleNamespace(pk=3, member_id=8, status=status,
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
    ("none", "", "no", "left_to_staff", 1), ("none", "no", "yes", "none", 0), ("left_to_staff", "no", "yes", "none", 1),
    ("left_to_staff", "no", "no", "left_to_staff", 0)])
def test_a_group_booking_can_change_its_answer(monkeypatch, effect, previous, answer, after, notices):
    row, sent = _reply(monkeypatch, effect, previous, answer)
    assert (row.answer, row.effect, len(sent)) == (answer, after, notices)


@pytest.mark.parametrize("effect", ["released", "due_case"])
def test_a_released_place_stays_final(monkeypatch, effect):
    with pytest.raises(ProgrammeError) as refused:
        _reply(monkeypatch, effect, "no", "yes")
    assert refused.value.detail["code"] == "attendance_final"


def test_the_taken_back_notice_says_so_and_stays_deliverable(monkeypatch):
    """B01 r3 F1: the notice built for a Yes is worded and checked as a Yes."""
    from apps.hardware_requests import notifications_p2
    from apps.integrations import notification_links
    from apps.makerspaces import platform, servability

    sent = {}
    monkeypatch.setattr(notifications_p2, "fanout", lambda **kw: sent.update(kw))
    monkeypatch.setattr(notifications_p2, "revision", lambda *parts: "r")
    monkeypatch.setattr(notifications_p2, "safe_adapter", lambda function: function)
    monkeypatch.setattr(notification_links, "local_link", lambda *a: "link")
    event = SimpleNamespace(pk=1, title="Build night", makerspace=None, makerspace_id=5)
    reply = SimpleNamespace(pk=3, answer="yes", effect="none", replied_at=None, event=event,
                            registration=SimpleNamespace(status="registered"))
    notices_r2_l21a.reply_notice(reply)
    assert "after all" in sent["staff"]()["subject"]

    models = __import__("apps.events.models", fromlist=["EventAttendanceReply"])
    monkeypatch.setattr(models, "EventAttendanceReply", SimpleNamespace(objects=SimpleNamespace(
        select_related=lambda *a: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: reply)))))
    for name in ("feature_enabled", "module_enabled"):
        monkeypatch.setattr(platform, name, lambda *a: True)
    monkeypatch.setattr(servability, "is_servable", lambda space, **_more: True)
    envelope = SimpleNamespace(context=sent["context"], audience="staff", source_id=3, makerspace_id=5)
    assert notices_r2_l21a.reply_eligible(envelope)
    reply.answer = "no"
    assert not notices_r2_l21a.reply_eligible(envelope)


@pytest.mark.parametrize("effect", ["left_to_staff", "none"])
@pytest.mark.parametrize("status", ["cancelled", "rejected"])
def test_yes_is_refused_once_the_place_is_gone(monkeypatch, effect, status):
    """B01 r4 F1: no "still coming" and no "keep their place" for a place nobody holds."""
    told = []
    monkeypatch.setattr(notices_r2_l21a, "reply_notice", told.append)
    with pytest.raises(ProgrammeError) as refused:
        _reply(monkeypatch, effect, "no", "yes", status=status)
    assert refused.value.detail["code"] == "attendance_final" and told == []
