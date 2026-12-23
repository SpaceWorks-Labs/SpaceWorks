"""backend-B24 F4: "Renew all" reaches every card, 500 at a press."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.id_programmes import views_cards
from apps.id_programmes.models import IdProgrammeCard
from tests.card_designs.flow_cd_world import pair, send
from tests.id_programmes.test_flow_ip_routes import _world


@pytest.mark.parametrize("action,order", [("renew", ("updated_at", "pk")), ("approve", ("created_at", "pk"))])
def test_renew_takes_the_least_recently_changed_cards(monkeypatch, action, order):
    seen = {}

    class Rows(list):
        def filter(self, **kwargs):
            return self

        def order_by(self, *fields):
            seen["order"] = fields
            return self

        def values_list(self, *args, **kwargs):
            return self

    monkeypatch.setattr(views_cards, "programme_for", lambda *args: SimpleNamespace(cards=Rows([3, 1])))
    monkeypatch.setattr(views_cards.cards, "decide", lambda actor, programme, name, ids, reason: ids)
    request = APIRequestFactory().post("/", {"action": action, "all": True}, format="json")
    force_authenticate(request, SimpleNamespace(is_authenticated=True, is_active=True, pk=1))
    response = views_cards.ProgrammeDecisionView.as_view()(request, pk=1)
    assert (response.status_code, response.data, seen["order"]) == (200, {"changed": 2}, order)


@pytest.mark.django_db
def test_two_presses_renew_all_501_cards():
    w = _world("b24-renew")
    w.prog.validity_mode, w.prog.validity_days = "days", 30
    w.prog.save(update_fields=["validity_mode", "validity_days"])
    IdProgrammeCard.objects.filter(programme=w.prog).delete()
    for index in range(1, 502):
        IdProgrammeCard.objects.create(programme=w.prog, makerspace=w.space, status="approved", source="manual",
                                       sequence=index, id_number=f"B24-{index}")
    body = {"action": "renew", "all": True}
    first = send(w.sm, "admin-id-programme-decide", {"pk": w.prog.pk}, body)
    second = send(w.sm, "admin-id-programme-decide", {"pk": w.prog.pk}, body)
    assert pair(first) == pair(second) == (200, None)
    assert not w.prog.cards.filter(expires_at__isnull=True).exists()
