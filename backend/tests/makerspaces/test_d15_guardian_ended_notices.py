"""d15 F2: a guardian who is disconnected and a member whose consent ended are each told, without names or reasons."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.makerspaces import notifications_guardian as notices

SAVED = datetime(2027, 1, 1, tzinfo=UTC)
SPACE = SimpleNamespace(pk=1, name="Rivera Lab", slug="rivera")


def _profile(guardian_id=None):
    return SimpleNamespace(pk=6, user_id=40, user=SimpleNamespace(pk=40), guardian_user_id=guardian_id,
                           updated_at=SAVED, makerspace=SPACE)


@pytest.mark.parametrize(("former", "now", "ended", "roles"), [
    (5, None, 1, ["guardian", "member"]),  # removed
    (5, 8, 1, ["guardian", "member"]),  # replaced by another account
    (5, 5, 0, []),  # the same guardian: nothing happened
    (None, None, 2, ["member"]),  # a signature at the desk ended
    (5, None, 0, ["guardian"]),  # disconnected before signing
])
def test_who_hears_of_it(monkeypatch, former, now, ended, roles):
    told = Mock()
    monkeypatch.setattr(notices, "notify_ended", told)

    notices.tell_ended(_profile(now), SimpleNamespace(pk=former) if former else None, ended)

    assert [call.args[2] for call in told.call_args_list] == roles


@pytest.mark.parametrize("role", ["guardian", "member"])
def test_the_text_names_nobody_and_gives_no_reason(monkeypatch, role):
    queued = Mock()
    monkeypatch.setattr(notices, "fanout", queued)
    monkeypatch.setattr(notices, "local_link", lambda *_: "/m/rivera")
    recipient = SimpleNamespace(pk=5) if role == "guardian" else None

    notices.notify_ended.__wrapped__(_profile(), recipient, role, SAVED.isoformat())

    sent = queued.call_args.kwargs
    assert sent["owner"].pk == (5 if role == "guardian" else 40) and sent["staff"] is None
    message = sent["own"]()
    words = (message["subject"] + " " + message["text"]).lower()
    assert "rivera lab" in words
    assert not any(word in words for word in ("removed", "replaced", "minor", "under age", "child", "address"))


@pytest.mark.parametrize(("role", "recipient", "current", "expected"), [
    ("member", 40, None, True), ("member", 41, None, False),
    ("guardian", 5, None, True), ("guardian", 5, 5, False),  # connected again: the notice is out of date
])
def test_delivery_is_to_the_person_concerned_while_it_is_true(monkeypatch, role, recipient, current, expected):
    profile = _profile(current)
    rows = Mock()
    rows.select_related.return_value.filter.return_value.first.return_value = profile
    monkeypatch.setattr(notices.rbac, "scope_notification_policy", lambda *_, **__: rows)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space: True)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_: True)
    envelope = SimpleNamespace(event=notices.ENDED, source_id="6", makerspace_id=1, recipient_id=recipient,
                               audience="requester", context={"role": role})

    assert notices.eligible(envelope) is expected
