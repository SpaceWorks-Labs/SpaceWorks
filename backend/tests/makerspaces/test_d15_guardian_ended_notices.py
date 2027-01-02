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
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_: True)
    envelope = SimpleNamespace(event=notices.ENDED, source_id="6", makerspace_id=1, recipient_id=recipient,
                               audience="requester", context={"role": role})

    assert notices.eligible(envelope) is expected


@pytest.mark.parametrize(("former", "ended", "address", "mailed"), [
    (None, 1, "g@family.test", 1),  # a signature at the desk
    (None, 1, "", 0),  # nothing stored: nobody to write to
    (None, 0, "g@family.test", 0),  # no consent ended
    (5, 1, "g@family.test", 0),  # an account has the in-app notice
])
def test_a_guardian_without_an_account_is_mailed_after_the_commit(monkeypatch, former, ended, address, mailed):
    later, mail = [], Mock()
    monkeypatch.setattr(notices, "notify_ended", Mock())
    monkeypatch.setattr(notices, "mail_ended", mail)
    monkeypatch.setattr(notices.transaction, "on_commit", lambda call, robust: later.append(call))

    notices.tell_ended(_profile(), SimpleNamespace(pk=former) if former else None, ended, address)

    assert mail.call_count == 0
    for call in later:
        call()
    assert mail.call_count == mailed


@pytest.mark.parametrize("refused", [False, True])
def test_the_mail_says_no_more_than_the_consent_mail_and_skips_a_not_me_address(monkeypatch, refused):
    from contextlib import nullcontext

    sent = Mock()
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email", sent)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_: True)
    monkeypatch.setattr("apps.makerspaces.guardian_link.refuses", lambda *_: refused)
    monkeypatch.setattr("config.locale_resolution.override_for", lambda *_, **__: nullcontext())

    notices.mail_ended(_profile(), "g@family.test")

    assert sent.call_count == (0 if refused else 1)
    if not refused:
        words = (sent.call_args.kwargs["subject"] + " " + sent.call_args.kwargs["text_body"]).lower()
        assert sent.call_args.kwargs["to_email"] == "g@family.test" and "rivera lab" in words
        assert not any(word in words for word in ("removed", "replaced", "minor", "under age", "birth"))
