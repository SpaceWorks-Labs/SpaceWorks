"""persona-fx-borrowers F5 without a database: which numbers are the same, and what the desk is told."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.admin_api import views_walk_in
from apps.makerspaces import walk_in_matching as matching


@pytest.mark.parametrize("one,other,same", [
    ("0151 234567", "0151/234-567", True), ("0151 23456789", "+49 151 23456789", True),
    ("0049 151 23456789", "+49 (151) 23456789", True), ("0151 234567", "0151 234568", False),
    ("12345", "12345", False), ("", "", False), ("234567", "0151 234567", False),
])
def test_two_spellings_of_one_number_are_the_same(one, other, same):
    assert matching.same_phone(one, other) is same and matching.same_phone(other, one) is same


@pytest.mark.parametrize("term,digits", [("234567", "234567"), ("0151 234567", "151234567"), ("+49 151 234567", "49151234567"),
                                         ("12345", ""), ("Ada 234567", ""), ("", "")])
def test_only_a_text_of_six_or_more_digits_searches_phones(term, digits):
    assert matching.search_digits(term) == digits


def test_a_phone_is_searched_for_walk_ins_only():
    walk_in = SimpleNamespace(is_walk_in=True, phone="0151 234-567")
    assert matching.phone_contains(walk_in, "234567")
    assert not matching.phone_contains(walk_in, "")
    walk_in.is_walk_in = False
    assert not matching.phone_contains(walk_in, "234567")


def _post(monkeypatch, body, create):
    monkeypatch.setattr(views_walk_in, "_makerspace_for_action", lambda *_: SimpleNamespace(id=1, pk=1))
    monkeypatch.setattr(views_walk_in, "_require", lambda *_: None)
    monkeypatch.setattr(views_walk_in, "create_walk_in_member", create)
    monkeypatch.setattr(views_walk_in.WalkInMemberCreateView, "permission_classes", [])
    request = APIRequestFactory().post("/", body, format="json")
    force_authenticate(request, user=SimpleNamespace(pk=1, is_authenticated=True))
    return views_walk_in.WalkInMemberCreateView.as_view()(request, makerspace_id=1)


@pytest.mark.parametrize("named,shown", [(True, "Ada"), (False, "walkin_ada")])
def test_a_known_number_answers_409_with_names_only(monkeypatch, named, shown):
    monkeypatch.setattr(matching, "pii_visible", lambda *_: named)
    ada = SimpleNamespace(pk=5, display_name="Ada", username="walkin_ada", access_status="restricted")

    def create(actor, makerspace, **_kwargs):
        raise matching.PossibleDuplicate(actor, makerspace, [ada])
    answer = _post(monkeypatch, {"display_name": "Ada L", "phone": "0151 234567"}, create)
    assert answer.status_code == 409 and answer.data["code"] == "possible_duplicate"
    assert answer.data["candidates"] == [{"user_id": 5, "display_name": shown}]
