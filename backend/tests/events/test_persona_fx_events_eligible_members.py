"""persona-fx-events F5 (decision 2143): the door's member picker searches and pages instead of one unbounded list.

The first tests are database-free; the last ones need PostgreSQL.
"""
import pytest
from rest_framework.exceptions import ValidationError

from apps.events.views_admin_eligible_members import MIN_SEARCH_LENGTH, person_search_q, search_term


def test_a_missing_or_blank_term_lists_without_a_filter():
    assert search_term({}) == ""
    assert search_term({"q": "   "}) == ""


def test_a_one_letter_term_is_refused_not_run():
    assert MIN_SEARCH_LENGTH == 2
    with pytest.raises(ValidationError) as caught:
        search_term({"q": " a "})
    assert "q" in caught.value.detail


def test_a_term_is_trimmed():
    assert search_term({"q": "  ann "}) == "ann"


def test_the_search_covers_name_and_email_and_only_digits_reach_the_member_number():
    text = str(person_search_q("ann", "user__", 7))
    for field in ("display_name", "first_name", "last_name", "username", "email"):
        assert f"user__{field}__icontains" in text
    assert "Exists" not in text
    assert "Exists" in str(person_search_q("M-0042", "user__", 7))


# --- PostgreSQL ---------------------------------------------------------------------------------------------------

def _url(event, query=""):
    return f"/api/v1/admin/events/{event.pk}/eligible-members/{query}"


@pytest.mark.django_db
def test_q_returns_only_matching_scoped_members_in_the_list_envelope():
    from tests.events.test_staff_registration_p13 import authed, make_event, make_space, manager, member
    space, other = make_space("fxd-picker"), make_space("fxd-picker-other")
    staff = manager(space)
    ann = member(space, "ann", display_name="Ann Example")
    member(space, "bob", display_name="Bob Example")
    member(other, "annex", display_name="Ann Elsewhere")  # another space: never offered
    event = make_event(space)

    response = authed(staff).get(_url(event, "?q=ann"))
    assert response.status_code == 200, response.data
    assert set(response.data) == {"count", "next", "previous", "results"}
    assert [row["member_id"] for row in response.data["results"]] == [ann.pk]
    assert response.data["count"] == 1


@pytest.mark.django_db
def test_a_member_number_finds_its_member_and_a_short_term_is_a_400():
    from apps.makerspaces.models import MakerspaceMembership
    from tests.events.test_staff_registration_p13 import authed, make_event, make_space, manager, member
    space = make_space("fxd-picker-number")
    staff = manager(space)
    numbered = member(space, "numbered", display_name="Numbered Person")
    member(space, "plain", display_name="Plain Person")
    MakerspaceMembership.objects.filter(user=numbered, makerspace=space).update(member_number=4242)
    event = make_event(space)
    client = authed(staff)
    found = client.get(_url(event, "?q=4242"))
    assert [row["member_id"] for row in found.data["results"]] == [numbered.pk]
    assert client.get(_url(event, "?q=a")).status_code == 400


@pytest.mark.django_db
def test_the_list_pages_at_the_list_convention_size():
    from tests.events.test_staff_registration_p13 import authed, make_event, make_space, manager, member
    space = make_space("fxd-picker-pages")
    staff = manager(space)
    for index in range(26):
        member(space, f"m{index:02d}", display_name=f"Member {index:02d}")
    event = make_event(space)
    first = authed(staff).get(_url(event))
    assert first.data["count"] >= 26 and len(first.data["results"]) == 24 and first.data["next"]
