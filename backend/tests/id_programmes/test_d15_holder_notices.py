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
