"""backend-B24 F4, backend-B24-r2 F7: "Renew all" reaches every card, 500 at a press, also when two people press."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest
from django.db import connections
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.id_programmes import cards, views_cards
from apps.id_programmes.models import IdProgramme, IdProgrammeCard
from tests.card_designs.flow_cd_world import pair, send
from tests.id_programmes.test_flow_ip_routes import _world


class Rows(list):
    """Records what the choice of cards asked, in order."""

    def __init__(self, items, seen):
        super().__init__(items)
        self.seen = seen

    def filter(self, **kwargs):
        return self

    exclude = filter

    def order_by(self, *fields):
        self.seen.append(fields)
        return self

    def values_list(self, *args, **kwargs):
        return self

    def count(self):
        return 4


@pytest.mark.parametrize("action,order", [("renew", ("updated_at", "pk")), ("approve", ("created_at", "pk"))])
def test_all_chooses_the_first_in_line_under_the_programme_lock(monkeypatch, action, order):
    seen = []
    programme = SimpleNamespace(pk=1, makerspace_id=2, cards=Rows([3, 1], seen), validity_mode="days", validity_days=30)
    locked = SimpleNamespace(get=lambda pk: seen.append("locked") or programme)
    monkeypatch.setattr(IdProgramme, "objects", SimpleNamespace(select_for_update=lambda: locked))
    monkeypatch.setattr(cards, "lock_makerspaces", lambda ids, role, **_more: seen.append("space"))
    monkeypatch.setattr(cards, "decide", lambda actor, row, name, ids, *_rest: ids)
    assert cards.decide_all.__wrapped__(None, programme, action) == ([3, 1], 4)
    assert seen == ["space", "locked", order, order]


def test_the_answer_says_how_many_still_wait(monkeypatch):
    monkeypatch.setattr(views_cards, "programme_for", lambda *args: None)
    monkeypatch.setattr(views_cards.cards, "decide_all", lambda actor, programme, action: ([3, 1], 4))
    request = APIRequestFactory().post("/", {"action": "renew", "all": True}, format="json")
    force_authenticate(request, SimpleNamespace(is_authenticated=True, is_active=True, pk=1))
    response = views_cards.ProgrammeDecisionView.as_view()(request, pk=1)
    assert (response.status_code, response.data) == (200, {"changed": 2, "remaining": 4})


def _approved(slug, count):
    w = _world(slug)
    w.prog.validity_mode, w.prog.validity_days = "days", 30
    w.prog.save(update_fields=["validity_mode", "validity_days"])
    IdProgrammeCard.objects.filter(programme=w.prog).delete()
    for index in range(1, count + 1):
        IdProgrammeCard.objects.create(programme=w.prog, makerspace=w.space, status="approved", source="manual",
                                       sequence=index, id_number=f"B24-{index}")
    return w


@pytest.mark.django_db
def test_two_presses_renew_all_501_cards():
    w = _approved("b24-renew", 501)
    body = {"action": "renew", "all": True}
    first = send(w.sm, "admin-id-programme-decide", {"pk": w.prog.pk}, body)
    second = send(w.sm, "admin-id-programme-decide", {"pk": w.prog.pk}, body)
    third = send(w.sm, "admin-id-programme-decide", {"pk": w.prog.pk}, body)
    assert pair(first) == pair(second) == pair(third) == (200, None)
    assert [row.json() for row in (first, second, third)] == [
        {"changed": 500, "remaining": 1}, {"changed": 1, "remaining": 0}, {"changed": 0, "remaining": 0}]
    assert not w.prog.cards.filter(expires_at__isnull=True).exists()


@pytest.mark.django_db(transaction=True)
def test_two_people_pressing_at_once_renew_all_900_cards():
    w = _approved("b24-together", 900)
    start = Barrier(2)

    def press():
        try:
            start.wait(30)
            return {card.pk for card in cards.decide_all(w.sm, w.prog, "renew")[0]}
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        one, two = [job.result(300) for job in [pool.submit(press), pool.submit(press)]]
    assert not one & two and len(one | two) == 900
    assert not w.prog.cards.filter(expires_at__isnull=True).exists()
