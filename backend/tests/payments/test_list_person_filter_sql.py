"""The payment list's `id` filter, checked without a database (screens-01b F6)."""

import pytest
from rest_framework.exceptions import ValidationError

from apps.makerspaces.member_search import search_term
from apps.payments.list_person_filter import narrow_by_person
from apps.payments.models import Payment


def test_the_id_filter_narrows_the_scoped_queryset():
    scoped = Payment.objects.filter(makerspace_id=4)
    where = str(narrow_by_person(scoped, {"id": "99"}).query).split("WHERE")[1]
    assert '"makerspace_id" = 4' in where
    assert '"id" = 99' in where


@pytest.mark.parametrize("raw", ["abc", "0", "-1", "9" * 30])
def test_a_wrong_id_is_a_400_on_that_field(raw):
    with pytest.raises(ValidationError) as refused:
        narrow_by_person(Payment.objects.all(), {"id": raw})
    assert "id" in refused.value.detail


def test_a_one_letter_member_search_is_refused():
    assert search_term({"q": "  "}) == ""
    with pytest.raises(ValidationError):
        search_term({"q": "a"})
