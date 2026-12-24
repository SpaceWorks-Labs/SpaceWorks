"""backend-B25-r2 F5: a withdrawn answer is not printed and does not match a smart group."""
from types import SimpleNamespace

import pytest

from apps.card_designs import holders_member_answers as cards
from apps.groupings import smart_facts
from apps.makerspaces import membership_admission_forms
from apps.member_answers import store

QUESTION = {"id": "q1", "printable": True, "type": "text"}
ROW = SimpleNamespace(user_id=7, application_schema={"questions": [QUESTION]})


@pytest.fixture(autouse=True)
def snapshot(monkeypatch):
    monkeypatch.setattr(membership_admission_forms, "answers_for",
                        lambda _row: {"answers": [{"id": "q1", "type": "text", "value": "Old"}]})


@pytest.mark.parametrize(("on", "stored", "printed"), [
    (True, {}, {}), (True, {"q1": "New"}, {"field:q1": "New"}), (False, {}, {"field:q1": "Old"}),
])
def test_the_card_prints_the_current_answer(monkeypatch, on, stored, printed):
    monkeypatch.setattr(store, "feature_on", lambda _space: on)
    monkeypatch.setattr(store, "stored_answers", lambda *_, **__: stored)
    member = SimpleNamespace(makerspace=object(), _render_request=ROW)
    assert cards.printable_values(member) == printed


def test_a_smart_group_reads_the_current_answer(monkeypatch):
    monkeypatch.setattr(store, "feature_on", lambda _space: True)
    monkeypatch.setattr(store, "batch_stored_answers", lambda _space, keys: {m.pk: {} for m in keys})
    assert smart_facts._current_answers(object(), [(1, 7)], {7: ROW}) == {1: {}}
