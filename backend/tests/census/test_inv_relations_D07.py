"""Writable serializer relations of serializers that no operation accepts as input are response-only (obligation 4).

Each pinned `serializer|path` re-proves the premise on every run: the serializer (and nothing inheriting from it) is in
no operation's request/parameter closure and is never constructed with `data=`. See inv_relations_D07.
"""
import pytest

from tests.census.inv_pins_D07 import pinned, qualifying
from tests.census.inv_relations_D07 import input_closure, is_input

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.inv_relations]


def eligible():
    from tests.census.inv_open_sets_D07 import open_serializer_relations
    relations, _errors = open_serializer_relations()
    return ["|".join(item) for item in relations]


CASES = eligible() if qualifying() else sorted(pinned("serializer"))


def test_request_closure_is_complete():
    closure, errors = input_closure()
    assert closure
    assert errors == (), errors[:10]


@pytest.mark.parametrize("entry", CASES)
def test_relation_of_a_response_only_serializer_is_not_a_request_input(entry):
    serializer, _bar, path = entry.partition("|")
    assert is_input(serializer) is False, (serializer, path, "an operation accepts this serializer as input")
