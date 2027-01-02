"""Without a database: an address that stands on several people is never guessed (``person_by_email``)."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.makerspaces.person_by_email import person_by_email

ACCOUNT, WALK_IN, OTHER = (SimpleNamespace(pk=31, is_walk_in=False), SimpleNamespace(pk=42, is_walk_in=True),
                           SimpleNamespace(pk=43, is_walk_in=True))


def _users(*people):
    return SimpleNamespace(filter=lambda **kw: SimpleNamespace(order_by=lambda *names: list(people)))


@pytest.mark.parametrize("people, found", [((ACCOUNT,), ACCOUNT), ((WALK_IN,), WALK_IN), ((), None)],
                         ids=["an-account", "added-at-the-desk", "nobody"])
def test_the_only_match_is_taken(people, found):
    assert person_by_email(_users(*people), "a@example.test", field="user_email") is found


@pytest.mark.parametrize("people, numbers", [
    ((ACCOUNT, WALK_IN), "31, 42 (added at the desk)"),
    ((WALK_IN, OTHER), "42 (added at the desk), 43 (added at the desk)"),
], ids=["account-and-walk-in", "two-walk-ins"])
def test_several_matches_ask_for_the_account_number(people, numbers):
    with pytest.raises(ValidationError) as asked:
        person_by_email(_users(*people), "a@example.test", field="user_email")
    assert numbers in str(asked.value.detail["user_email"][0])
