"""line-web-02-r2 F8 (P1-F14, decision 2063): the public bookable-space list is the standard
DRF envelope `{count, next, previous, results}` in pages of 24, never a bare or capped array."""
import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from tests.bookings.test_public_api import list_url, make_makerspace, make_space

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clear_throttles():
    cache.clear()
    yield
    cache.clear()


def test_thirty_public_spaces_page_with_next_and_the_rest_on_page_two():
    makerspace = make_makerspace("paged-public-spaces")
    for number in range(30):
        make_space(makerspace, f"Room {number:02d}")

    first = APIClient().get(list_url(makerspace))
    assert first.status_code == 200
    assert set(first.data) == {"count", "next", "previous", "results"}
    assert first.data["count"] == 30
    assert len(first.data["results"]) == 24
    assert first.data["previous"] is None
    assert "page=2" in first.data["next"]

    second = APIClient().get(first.data["next"])
    assert second.status_code == 200
    assert second.data["next"] is None
    assert [row["name"] for row in second.data["results"]] == [f"Room {n:02d}" for n in range(24, 30)]
