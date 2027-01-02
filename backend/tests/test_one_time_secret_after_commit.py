"""A secret shown only once must arrive even when the work that follows the commit fails."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock


def _refused(*_args, **_kwargs):
    raise RuntimeError("the space is closed")


def test_booking_invite_send_survives_a_refused_audit(monkeypatch):
    from apps.bookings import services_staff_grants as grants

    chat = Mock()
    monkeypatch.setattr("apps.makerspaces.platform.member_area_url", lambda _space: "https://space.test/m/space")
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email", lambda **_kwargs: object())
    monkeypatch.setattr("apps.integrations.transient_mail.accepted", lambda _log: False)
    monkeypatch.setattr("apps.integrations.invite_chat.dispatch_invite_chat", chat)
    monkeypatch.setattr(grants, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(grants, "lock_makerspace", _refused)
    row = SimpleNamespace(pk=7, makerspace_id=1, makerspace=object(), created_by=object())

    assert grants._send_invite(row, "a@example.test", "token") is False
    chat.assert_called_once()


def test_organization_invitation_send_survives_failing_chat_and_audit(monkeypatch):
    from apps.organizations import invitation_delivery as delivery

    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **_kwargs: SimpleNamespace(status="sent"))
    monkeypatch.setattr("apps.integrations.invite_chat.dispatch_invite_chat", _refused)
    monkeypatch.setattr(delivery, "chat_space", lambda _organization: object())
    monkeypatch.setattr(delivery.audit, "record", _refused)
    invitation = SimpleNamespace(pk=3, organization=SimpleNamespace(pk=1, name="Org"))

    assert delivery.send(invitation, "a@example.test", "token", object()) == (True, False)
