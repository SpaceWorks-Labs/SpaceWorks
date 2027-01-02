"""Who recorded an erasure request is named only to staff who may know that colleague. No database."""
from types import SimpleNamespace as NS

import pytest

from apps.integrations.models_contract import NotificationDelivery
from apps.audit.models import AuditLog
from apps.makerspaces.erasure_origins import recorded_origins
from tests.admin_api.test_unit_scope_shared_lists import ACTOR, FAR, HIDDEN, NEAR, A, _user, limits, unit  # noqa: F401


class Rows(list):
    """Stands in for a queryset: every step gives the same rows."""

    def _same(self, *args, **kwargs):
        return self
    select_related = filter = order_by = values_list = annotate = _same


@pytest.fixture
def recorded(monkeypatch):
    people = {1: _user(ACTOR.pk), 2: _user(NEAR), 3: _user(FAR), 4: None}
    monkeypatch.setattr(AuditLog, "objects", Rows(NS(target_id=str(pk), actor=who) for pk, who in people.items()))
    monkeypatch.setattr(NotificationDelivery, "objects", Rows([("3", "yesterday")]))
    return [NS(pk=pk, told_at=None) for pk in people]


def test_the_recorder_is_named_only_to_who_may_know_them(unit, recorded):  # noqa: F811
    def names():
        found = recorded_origins(recorded, 7, ACTOR)
        assert found[3]["told_at"] == "yesterday" and found[1]["told_at"] is None
        return [found[pk]["recorded_by"] for pk in (1, 2, 3, 4)]
    assert names() == ["user3", "user4", "user9", ""]
    unit.narrow = {A.MANAGE_MEMBERS}
    unit.asked.clear()
    assert names() == ["user3", "user4", HIDDEN, ""]
    assert unit.asked == [A.MANAGE_MEMBERS]  # once a page


def test_an_empty_page_asks_nothing(unit):  # noqa: F811
    assert recorded_origins([], 7, ACTOR) == {}
    assert unit.asked == []


def test_the_kept_time_answers_when_the_delivery_is_gone(unit, recorded):  # noqa: F811
    recorded[0].told_at, recorded[2].told_at = "last year", "a week ago"
    found = recorded_origins(recorded, 7, ACTOR)
    assert [found[pk]["told_at"] for pk in (1, 2, 3)] == ["last year", None, "a week ago"]  # the earlier of the two
