"""Decision 2426: who left a space is still told what concerns their own money or claim, through ``eligible()``."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.integrations import after_leaving, notification_resolution, notification_sources

PEOPLE = {"member": SimpleNamespace(status="active", receives_notifications=True),
          "muted": SimpleNamespace(status="active", receives_notifications=False),
          "former": SimpleNamespace(status="revoked", receives_notifications=True),
          "never": None}
LISTED = sorted(after_leaving.KEEPS)


def _envelope(source_kind, event):
    space = SimpleNamespace(pk=1, refresh_from_db=lambda: None)
    return SimpleNamespace(source_kind=source_kind, event=event, stream="membership", feature="members", scope={},
                           audience="member", recipient_id=8, makerspace=space, refresh_from_db=lambda: None)


def _world(monkeypatch, who, *, account=True):
    """The person's membership and account; everything else about delivery says yes."""
    from apps.integrations import recipients, recipients_owners

    accounts = MagicMock()
    accounts.return_value.filter.return_value.exists.return_value = account
    for module in (after_leaving, recipients_owners):
        monkeypatch.setattr(module, "owner_accounts", accounts)
        monkeypatch.setattr(module, "owner_membership", lambda *_: PEOPLE[who])
    monkeypatch.setattr(notification_resolution, "source_eligible", lambda _envelope: True)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr(recipients, "feature_available", lambda *_, **__: True)
    return accounts


@pytest.mark.parametrize("who", sorted(PEOPLE))
@pytest.mark.parametrize(("source_kind", "event"), LISTED)
def test_a_listed_message_reaches_member_former_member_and_never_member(monkeypatch, who, source_kind, event):
    _world(monkeypatch, who)
    money = after_leaving.KEEPS[(source_kind, event)] == after_leaving.MONEY

    assert notification_resolution.eligible(_envelope(source_kind, event)) is (who != "muted" or money)


@pytest.mark.parametrize(("who", "expected"), [("member", True), ("muted", False), ("former", False), ("never", True)])
@pytest.mark.parametrize(("source_kind", "event"), [
    ("card_designs.card_notice", "programme_card_decided"), ("members.capability", "member_capability_changed"),
])
def test_a_membership_matter_still_ends_with_the_membership(monkeypatch, who, expected, source_kind, event):
    _world(monkeypatch, who)

    assert notification_resolution.eligible(_envelope(source_kind, event)) is expected


@pytest.mark.parametrize("who", ["former", "muted"])
def test_nothing_reaches_a_merged_deleted_or_blocked_account(monkeypatch, who):
    accounts = _world(monkeypatch, who, account=False)

    assert notification_resolution.eligible(_envelope("payments.price_drop", "price_drop_settled")) is False
    asked = [call.kwargs for call in accounts.return_value.filter.call_args_list]
    assert any(kwargs.get("merged_into__isnull") and kwargs.get("retired_at__isnull") for kwargs in asked)


@pytest.mark.parametrize("who", sorted(PEOPLE))
def test_somebody_who_left_gets_it_by_mail_without_a_link_into_the_space(monkeypatch, who):
    _world(monkeypatch, who)
    envelope = _envelope("payments.price_drop", "price_drop_settled")
    envelope.message_body = '{"subject": "s", "text": "t", "link": "/m/rivera/member"}'

    rendered = notification_sources.render(envelope)

    assert rendered["link"] == ("" if who == "former" else "/m/rivera/member")
    assert after_leaving.mail_only(envelope) == ((["email"], False) if who == "former" else None)


@pytest.mark.parametrize("source_kind", ["payments.ledger", "payments.document", "payments.refund_case", "payments.l5",
                                         "payments.price_drop"])
def test_the_payment_ledger_needs_no_module(monkeypatch, source_kind):
    from apps.integrations.recipients_selection import feature_available

    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *_: False)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_: False)

    assert feature_available(SimpleNamespace(pk=1), "payments", source_kind=source_kind, event="charge_raised")


@pytest.mark.parametrize("asked", [{}, {"source_kind": ""}, {"source_kind": "finance.event_payout.review"}])
def test_a_policy_asked_without_a_message_is_not_a_question_about_somebody_who_left(asked):
    """Personal preferences, digest schedules and money digests ask what a person would get, with no event."""
    assert after_leaving.mail_only(SimpleNamespace(recipient_id=8, **asked)) is None
