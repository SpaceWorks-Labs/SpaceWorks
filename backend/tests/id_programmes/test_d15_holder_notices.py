"""d15 S1, S3, N2 (decision 2418): revoke, reinstate, renew and a deleted request are told to the person concerned."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.id_programmes import cards, holder_notices
from apps.id_programmes.models import IdProgrammeCard

SPACE = SimpleNamespace(pk=1, name="Rivera Lab", slug="rivera")


def _card(pk, user_id=None, email="", status="pending", source=IdProgrammeCard.Source.FORM):
    return SimpleNamespace(pk=pk, user_id=user_id, email=email, status=status, source=source, sequence=None,
                           issued_at=None, id_number="", photo_object_key="", makerspace=SPACE, makerspace_id=1,
                           programme_id=2, delete=Mock())


def test_accounts_get_one_notice_job_and_others_a_mail_after_the_commit(monkeypatch):
    accounts, mails, later = Mock(), Mock(), []
    monkeypatch.setattr(holder_notices, "tell_accounts", accounts)
    monkeypatch.setattr(holder_notices, "mail_holders", mails)
    monkeypatch.setattr(holder_notices.transaction, "on_commit", lambda call, robust: later.append(call))

    holder_notices.tell(SPACE, [_card(3, user_id=8), _card(4, user_id=9), _card(5, email="a@b.test"), _card(6)])

    assert accounts.call_args.args[:2] == (1, [(3, 8), (4, 9)])
    assert mails.call_count == 0 and len(later) == 1  # not before the commit
    later[0]()
    mails.assert_called_once_with(SPACE, [(5, "a@b.test")], False)


@pytest.mark.parametrize(("status", "source", "told"), [
    ("pending", IdProgrammeCard.Source.FORM, 1),
    ("rejected", IdProgrammeCard.Source.FORM, 0),  # they already know
    ("pending", IdProgrammeCard.Source.MANUAL, 0),  # nobody asked for it
])
def test_deleting_a_card_somebody_asked_for_tells_them(monkeypatch, status, source, told):
    card = _card(3, user_id=8, status=status, source=source)
    monkeypatch.setattr(cards, "_lock_card", lambda _card: card)
    monkeypatch.setattr(cards, "on_revoke", Mock())
    monkeypatch.setattr(cards.audit, "record", Mock())
    tell = Mock()
    monkeypatch.setattr(cards, "tell", tell)

    cards.delete.__wrapped__(None, card)

    assert tell.call_count == told
    if told:
        tell.assert_called_once_with(SPACE, [card], removed=True)


@pytest.mark.parametrize("removed", [True, False])
def test_the_words_give_no_reason_and_a_deleted_request_points_to_the_staff(removed):
    subject, text = holder_notices._words(SPACE, removed, account=True)

    assert "Rivera Lab" in subject
    assert ("My cards" in text) is not removed
    assert not any(word in text.lower() for word in ("revoked", "reason", "deleted", "rejected"))


@pytest.mark.parametrize(("action", "status"), [("approve", "rejected"), ("reject", "pending")])
def test_each_real_decision_has_its_own_mark_and_reaches_a_holder_without_an_account(monkeypatch, action, status):
    from unittest.mock import MagicMock

    from apps.card_designs import notifications

    card = _card(3, email="a@b.test", status=status)
    card.save, card.expires_at, card.status_reason, card.programme = Mock(), None, "", None
    programmes, rows, later, decided, mail = MagicMock(), MagicMock(), [], Mock(), Mock()
    programme = SimpleNamespace(pk=2, makerspace=SPACE, makerspace_id=1)
    programmes.select_for_update.return_value.get.return_value = programme
    rows.select_for_update.return_value.filter.return_value.order_by.return_value = [card]
    monkeypatch.setattr(cards.IdProgramme, "objects", programmes)
    monkeypatch.setattr(cards.IdProgrammeCard, "objects", rows)
    for name in ("lock_makerspaces", "assign", "on_issue", "mail_request"):
        monkeypatch.setattr(cards, name, mail if name == "mail_request" else Mock())
    monkeypatch.setattr(cards, "expiry_for", lambda *_: None)
    monkeypatch.setattr(cards.audit, "record", Mock())
    monkeypatch.setattr(cards.transaction, "on_commit", lambda call, robust: later.append(call))
    monkeypatch.setattr(notifications, "programme_decided", decided)

    cards.decide.__wrapped__(None, programme, action, [3], reason="private")
    for call in later:
        call()

    assert decided.call_args.args[0] == 3 and decided.call_args.args[1]  # the mark of this decision
    mail.assert_called_once_with(SPACE, [card])
    cards.decide.__wrapped__(None, programme, action, [3], reason="private")  # a retry changes nothing
    assert mail.call_args.args == (SPACE, [])


def test_the_request_mail_goes_only_to_those_without_an_account(monkeypatch):
    mails, later = Mock(), []
    monkeypatch.setattr(holder_notices, "mail_holders", mails)
    monkeypatch.setattr(holder_notices.transaction, "on_commit", lambda call, robust: later.append(call))

    holder_notices.mail_request(SPACE, [_card(3, user_id=8, email="x@y.test"), _card(5, email="a@b.test")])
    holder_notices.mail_request(SPACE, [])
    for call in later:
        call()

    mails.assert_called_once_with(SPACE, [(5, "a@b.test")], True)
