"""Decision 1077 (593): a reader of space A asking for space B's activity feed has no standing there, so it is a 404.

Before this the feed answered an empty 200, which told the caller that space B exists and that they read it.
"""
import pytest
from django.urls import reverse

from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _get(actor, space):
    return authenticated_client(actor).get(reverse("admin-activity", args=[space.pk]))


def test_a_reader_of_one_space_gets_404_for_a_space_where_they_have_no_standing():
    home, other = make_space("act593-home"), make_space("act593-other")
    manager = staff_account(home, "act593-manager", "space_manager")
    assert _get(manager, home).status_code == 200
    assert _get(manager, other).status_code == 404


def test_a_missing_space_and_a_foreign_space_are_indistinguishable():
    home, other = make_space("act593-a"), make_space("act593-b")
    manager = staff_account(home, "act593-m", "space_manager")
    foreign = _get(manager, other)
    missing = authenticated_client(manager).get(reverse("admin-activity", args=[other.pk + 9999]))
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
