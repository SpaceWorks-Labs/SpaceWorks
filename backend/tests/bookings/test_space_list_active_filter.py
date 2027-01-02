"""screens-01a-r2 F5: the space picker asks for spaces in use, so retired ones cannot fill its first page."""
import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.admin_api.list_options import boolean_filter
from tests.bookings.admin_api_helpers import client_for, grant, space, tenant, user


@pytest.fixture
def listed(db):
    makerspace = tenant("active-filter")
    manager = user("active-filter-manager")
    grant(manager, makerspace)
    for number in range(24):
        space(makerspace, name=f"A bench {number:02}", is_active=False)
    space(makerspace, name="Z workshop")
    client = client_for(manager)
    url = reverse("admin-bookable-space-list-create", kwargs={"makerspace_id": makerspace.pk})
    return lambda **params: client.get(url, params)


def test_the_one_active_space_is_on_the_first_page(listed):
    response = listed(is_active="true", ordering="name", page=1)
    assert response.status_code == 200
    assert (response.data["count"], [row["name"] for row in response.data["results"]]) == (1, ["Z workshop"])


def test_without_the_filter_every_space_is_listed(listed):
    assert listed().data["count"] == 25
    assert listed(is_active="false").data["count"] == 24


def test_an_unknown_value_is_refused(listed):
    response = listed(is_active="maybe")
    assert response.status_code == 400 and "is_active" in str(response.data)


def test_the_switch_reads_true_false_or_nothing():
    assert [boolean_filter(params, "is_active") for params in ({}, {"is_active": ""}, {"is_active": "true"}, {"is_active": "false"})] == [
        None, None, True, False]
    with pytest.raises(ValidationError):
        boolean_filter({"is_active": "1"}, "is_active")


def test_the_filter_is_documented():
    from drf_spectacular.generators import SchemaGenerator

    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    get = next(item["get"] for path, item in paths.items() if path.endswith("/admin/makerspaces/{makerspace_id}/spaces/"))
    assert {"name": "is_active", "in": "query"}.items() <= next(row for row in get["parameters"] if row["name"] == "is_active").items()
