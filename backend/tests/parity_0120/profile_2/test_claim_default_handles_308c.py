"""Decision 308(c): the one-off upgrade backfill gives existing accounts their username as handle when it is
valid and free; everyone else keeps the blocking "Choose your username" step. Idempotent."""
from io import StringIO

import pytest
from django.core.management import call_command

from apps.makerspaces.models import PublicHandle
from apps.makerspaces.public_profile_handles import claim_for_signup

from .conftest import make_person

pytestmark = pytest.mark.django_db


def _handleless(username, **fields):
    user = make_person(username, **fields)
    PublicHandle.objects.filter(user=user).delete()
    return user


def _run():
    out = StringIO()
    call_command("claim_default_handles", stdout=out)
    return out.getvalue()


def test_valid_free_usernames_are_claimed_and_the_rest_are_left_to_choose():
    free = _handleless("free-maker")
    short = _handleless("shorty")
    short.username = "ab"  # not a valid handle: never replaced by a generated one (305 addendum)
    short.save(update_fields=["username"])
    keeper = make_person("kept-handle")
    claim_for_signup(keeper, "chosen-name")  # already chose a different handle: untouched

    output = _run()

    assert PublicHandle.objects.get(user=free).handle == "free-maker"
    assert not PublicHandle.objects.filter(user=short).exists()
    assert PublicHandle.objects.get(user=keeper).handle == "chosen-name"
    assert output.startswith("Handles claimed: ") and "left to choose at sign-in: " in output


def test_walk_in_accounts_are_skipped_and_a_second_run_changes_nothing():
    walk_in = _handleless("walk-in-person")
    walk_in.is_walk_in = True
    walk_in.save(update_fields=["is_walk_in"])
    _handleless("second-maker")

    _run()
    assert not PublicHandle.objects.filter(user=walk_in).exists()
    count = PublicHandle.objects.count()
    assert "Handles claimed: 0" in _run()
    assert PublicHandle.objects.count() == count


@pytest.mark.parametrize("opener", ["the update command", "the hourly sweep"])
def test_a_missing_profile_is_opened_for_a_member_but_never_for_a_walk_in(opener):
    from apps.makerspaces.models import AccountProfile
    from apps.makerspaces.notifications_profile_open import send_open_notices

    people = {"member": {}, "walk-in": {"is_walk_in": True}, "left": {"is_active": False}}
    for name, fields in people.items():
        person = people[name] = _handleless(f"{name}-profile")
        type(person).objects.filter(pk=person.pk).update(**fields or {"is_active": True})
    AccountProfile.objects.filter(user__in=people.values()).delete()

    _run() if opener == "the update command" else send_open_notices()

    opened = AccountProfile.objects.filter(user__in=people.values()).values_list("user_id", flat=True)
    assert list(opened) == [people["member"].pk]
