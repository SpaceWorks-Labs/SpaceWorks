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
                           programme_id=2, delete=Mock(), invite_digest="")


def _after_commit(monkeypatch, *, free):
    """The commit callbacks, the jobs stored for the tick, and every batch job run in the request."""
    from apps.integrations import fanout_jobs
    from apps.integrations.mail_providers import budget_config

    later, stored, jobs = [], Mock(), {name: Mock() for name in ("tell_accounts", "mail_cards", "decided_accounts",
                                                                   "mail_holders")}
    for name, job in jobs.items():
        job.__module__, job.__qualname__ = holder_notices.__name__, name
        monkeypatch.setattr(holder_notices, name, job)
    monkeypatch.setattr(holder_notices.transaction, "on_commit", lambda call, robust: later.append(call))
    monkeypatch.setattr(budget_config, "free_profile", lambda: free)
    monkeypatch.setattr(fanout_jobs, "enqueue_job", stored)
    return later, stored, jobs


@pytest.mark.parametrize(("count", "batches"), [(3, 1), (300, 2)])
@pytest.mark.parametrize("free", [False, True])
def test_the_request_prepares_nothing_and_the_cards_go_out_in_batches(monkeypatch, count, batches, free):
    later, stored, jobs = _after_commit(monkeypatch, free=free)

    holder_notices.tell(SPACE, [_card(pk, user_id=pk) for pk in range(1, count + 1)])  # no database access at all

    assert len(later) == 1 and stored.call_count == jobs["tell_accounts"].call_count == 0
    later[0]()
    assert (stored.call_count, jobs["tell_accounts"].call_count) == ((batches, 0) if free else (0, batches))
    if free:  # the space row comes first, so a worker or the tick knows whose job it is
        assert stored.call_args.args[2][0] is SPACE and len(stored.call_args.args[2][1]) <= holder_notices.BATCH


def test_holders_without_an_account_are_mailed_after_the_commit_and_a_deleted_card_keeps_its_address(monkeypatch):
    later, _stored, jobs = _after_commit(monkeypatch, free=False)

    holder_notices.tell(SPACE, [_card(5, email="a@b.test"), _card(6)])
    holder_notices.tell(SPACE, [_card(7, email="c@d.test")], removed=True)
    for call in later:
        call()

    jobs["mail_cards"].assert_called_once_with(SPACE, [5], False)  # ids only, the row is still there
    jobs["mail_holders"].assert_called_once_with(SPACE, ["c@d.test"], True)


def test_one_failing_card_does_not_silence_the_others(monkeypatch):
    from contextlib import nullcontext

    monkeypatch.setattr(holder_notices.transaction, "atomic", nullcontext)
    told = []

    def one(item):
        if item == 2:
            raise ValueError("broken row")
        told.append(item)

    holder_notices._each(one, [1, 2, 3])

    assert told == [1, 3]


@pytest.mark.parametrize(("status", "source", "told"), [
    ("pending", IdProgrammeCard.Source.FORM, 1),
    ("rejected", IdProgrammeCard.Source.FORM, 0),  # they already know
    ("pending", IdProgrammeCard.Source.MANUAL, 1),  # they hold an account and it was waiting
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

    card = _card(3, email="a@b.test", status=status)
    card.save, card.expires_at, card.status_reason, card.programme = Mock(), None, "", None
    programmes, rows, told = MagicMock(), MagicMock(), Mock()
    programme = SimpleNamespace(pk=2, makerspace=SPACE, makerspace_id=1)
    programmes.select_for_update.return_value.get.return_value = programme
    rows.select_for_update.return_value.filter.return_value.order_by.return_value = [card]
    monkeypatch.setattr(cards.IdProgramme, "objects", programmes)
    monkeypatch.setattr(cards.IdProgrammeCard, "objects", rows)
    for name in ("lock_makerspaces", "assign", "on_issue"):
        monkeypatch.setattr(cards, name, Mock())
    monkeypatch.setattr(cards, "tell_decided", told)
    monkeypatch.setattr(cards, "expiry_for", lambda *_: None)
    monkeypatch.setattr(cards.audit, "record", Mock())

    cards.decide.__wrapped__(None, programme, action, [3], reason="private")

    assert told.call_args.args[:2] == (SPACE, [card]) and told.call_args.args[2]  # the mark of this decision
    cards.decide.__wrapped__(None, programme, action, [3], reason="private")  # a retry changes nothing
    assert told.call_args.args[1] == []


def test_a_decision_goes_to_accounts_as_the_card_notice_and_to_others_as_a_mail(monkeypatch):
    later, _stored, jobs = _after_commit(monkeypatch, free=False)

    holder_notices.tell_decided(SPACE, [_card(3, user_id=8, email="x@y.test"), _card(5, email="a@b.test")], "mark")
    holder_notices.tell_decided(SPACE, [], "mark")
    for call in later:
        call()

    jobs["decided_accounts"].assert_called_once_with(SPACE, [3], "mark")
    jobs["mail_cards"].assert_called_once_with(SPACE, [5], True)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("count", [3, 300])
def test_the_request_side_of_telling_holders_makes_no_query_per_card(count):
    """PostgreSQL: the queries of the change itself do not grow with the number of cards."""
    from django.db import connection, transaction
    from django.test.utils import CaptureQueriesContext

    from apps.makerspaces.models import Makerspace

    space = Makerspace.objects.create(name="Batch Lab", slug=f"d15-batch-{count}")
    rows = [_card(pk, user_id=pk) for pk in range(1, count + 1)]
    with transaction.atomic():
        with CaptureQueriesContext(connection) as queries:
            holder_notices.tell(space, rows)
        transaction.set_rollback(True)  # nothing is sent

    assert len(queries) == 0
