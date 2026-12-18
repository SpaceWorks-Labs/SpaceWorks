"""COMP-3 notice proofs: tagging a machine out, and releasing it, tell the space's staff once; a refusal tells nobody."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.machines import tagout
from tests.machines.test_tagout_c3 import space_with_tagout

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]


@pytest.fixture
def emitted(monkeypatch):
    calls = []
    monkeypatch.setattr("apps.notifications.emit.emit_notification", lambda space, **kwargs: calls.append((space.pk, kwargs)))
    return calls


def test_tag_out_and_release_each_notify_staff_once_and_a_refusal_notifies_none(emitted):
    w = space_with_tagout("tag-notify")
    machine = w.machines[0]
    with pytest.raises(ValidationError):
        tagout.tag_out(machine, w.staff, "  ")
    assert emitted == []
    tagout.tag_out(machine, w.staff, "Guard cracked")
    assert [(space, call["event"]) for space, call in emitted] == [(w.space.pk, "safety.tagout_started")]
    assert emitted[0][1]["body"] == "Guard cracked" and machine.name in emitted[0][1]["title"]
    with pytest.raises(ValidationError):
        tagout.release(machine, w.staff, " ")
    assert len(emitted) == 1
    tagout.release(machine, w.staff, "Guard replaced, tested")
    assert [call["event"] for _space, call in emitted] == ["safety.tagout_started", "safety.tagout_released"]
