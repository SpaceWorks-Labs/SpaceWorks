"""Who is mailed about an event card, and how one pass shares its mails between events (R31). No database: the event
and the rows read are stand-ins, but every query is the real one, so a field that does not exist still fails."""
import re
from datetime import timedelta
from types import SimpleNamespace as Row

import pytest
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.card_designs import notifications
from apps.events import id_cards, id_cards_mail, models, notice_admission, tasks_id_cards
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notify import NotificationResult

NOW = timezone.now()
WRITTEN, MUTED = NotificationResult(True), NotificationResult(False)
FAILED = NotificationResult(False, failed_counts={"outbox": 1})


class World:
    """Card holders by event; a card's number is its holder's number."""

    def __init__(self, monkeypatch):
        self.events, self.holders, self.before, self.told = {}, {}, {}, []
        self.answers, self.asked, self.queries = {}, [], []
        world = self

        def fetch(rows):
            if rows._result_cache is None:
                rows._result_cache = world.read(rows)

        monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
        monkeypatch.setattr(models.Event, "objects", Row(
            filter=lambda pk, **_kw: Row(first=lambda: world.events[pk]), get=lambda pk: world.events[pk]))
        monkeypatch.setattr(notifications, "card_issued", self.card_issued)
        monkeypatch.setattr(notice_admission, "run_admitted", lambda _event, work: work())
        monkeypatch.setattr(id_cards, "reconcile_due", lambda limit: sorted(world.events))
        monkeypatch.setattr(id_cards, "reconcile_event", lambda _pk, mails=10, **_more: (0, 0))

    def event(self, pk, holders, starts_in=timedelta(days=1), answer=WRITTEN, before=()):
        self.events[pk] = models.Event(pk=pk, makerspace_id=3, starts_at=NOW + starts_in)
        self.holders[pk], self.before[pk], self.answers[pk] = list(holders), list(before), answer

    def read(self, rows):
        sql = str(rows.query)
        self.queries.append(sql)
        if rows.model is NotificationEnvelope:
            return list(self.told)
        assert rows.model is models.EventIdCard, sql
        event = int(re.search(r'"events_eventidcard"\."event_id" = (\d+)', sql)[1])
        return {("person_id", "pk"): [(pk, pk) for pk in self.holders[event]],
                ("pk",): self.holders[event] + self.before[event],
                ("person_id",): self.before[event]}[rows._fields]

    def card_issued(self, kind, pk):
        assert kind == "event_card"
        self.asked.append(pk)
        result = self.answers[next(event for event, holders in self.holders.items() if pk in holders)]
        if result is WRITTEN:
            self.told.append(pk)
        return result


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


def test_a_holder_is_told_once_and_the_card_query_can_be_built(world):
    world.event(8, [1, 2])
    assert id_cards_mail.send_card_mails(8) == 2 and sorted(world.told) == [1, 2]
    assert any('"issued_at" >=' in sql for sql in world.queries)
    assert id_cards_mail.send_card_mails(8) == 0 and len(world.asked) == 2


def test_a_holder_of_an_older_card_from_before_the_move_is_not_told_again(world):
    world.event(8, [1, 2], before=[2])
    assert id_cards_mail.send_card_mails(8) == 1 and world.told == [1]


@pytest.mark.parametrize(("answer", "tries"), [
    (MUTED, 1), (FAILED, 5 + id_cards_mail.SPARE_TRIES), (None, 5 + id_cards_mail.SPARE_TRIES), (WRITTEN, 5)])
def test_only_written_notices_count_and_the_tries_are_bounded(world, answer, tries):
    world.event(8, range(1, 101), answer=answer)
    assert id_cards_mail.send_card_mails(8, 5) == (5 if answer is WRITTEN else 0)
    assert len(world.asked) == tries


@pytest.mark.parametrize("answer", [MUTED, FAILED, None])
def test_holders_who_cannot_be_told_leave_the_mails_to_the_other_events(world, answer):
    world.event(1, range(1, 101), answer=answer)
    world.event(2, [201, 202])
    assert tasks_id_cards.reconcile_event_id_cards_task.run() == 2
    assert sorted(world.told) == [201, 202]


def test_the_event_that_starts_first_gets_its_share_beside_a_big_later_one(world):
    world.event(1, range(1, 1001), starts_in=timedelta(days=30))
    world.event(2, range(2001, 2101), starts_in=timedelta(days=1))
    tasks_id_cards.reconcile_event_id_cards_task.run()
    assert len(world.told) == tasks_id_cards.MAILS_PER_PASS
    assert sum(pk > 2000 for pk in world.told) == 25 and world.told[0] > 2000


def test_what_a_small_event_leaves_goes_to_the_big_one(world):
    world.event(1, range(1, 1001), starts_in=timedelta(days=30))
    world.event(2, [2001, 2002])
    tasks_id_cards.reconcile_event_id_cards_task.run()
    assert len(world.told) == tasks_id_cards.MAILS_PER_PASS and {2001, 2002} <= set(world.told)


def test_with_more_events_than_mails_the_first_to_start_are_served(world, monkeypatch):
    monkeypatch.setattr(tasks_id_cards, "MAILS_PER_PASS", 2)
    for pk, days in ((1, 9), (2, 3), (3, 1)):
        world.event(pk, range(pk * 100, pk * 100 + 5), starts_in=timedelta(days=days))
    tasks_id_cards.reconcile_event_id_cards_task.run()
    assert [pk // 100 for pk in world.told] == [3, 2]


def test_mails_that_fail_for_one_event_are_counted_and_do_not_stop_the_next(world, monkeypatch):
    from apps.operations.sweep_isolation import collect

    world.event(1, [1])
    world.event(2, [2], starts_in=timedelta(days=2))
    real = id_cards_mail.send_card_mails

    def send(event_id, limit):
        if event_id == 1:
            raise RuntimeError("fixture failure")
        return real(event_id, limit)

    monkeypatch.setattr(id_cards_mail, "send_card_mails", send)
    with collect() as failures:
        tasks_id_cards.reconcile_event_id_cards_task.run()
    assert world.told == [2] and failures.count == 1
