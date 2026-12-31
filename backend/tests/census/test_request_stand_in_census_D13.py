"""The D13 request stand-in carries what a view reads after its switch, so a pass past the switch is not a crash."""

from apps.inventory.equipment_picker import PickerPage
from tests.census import r15_support_census_D13 as support


def test_the_stand_in_request_pages_a_list_and_has_a_body(monkeypatch):
    monkeypatch.setattr(support, "actor", object)
    request = support.request_of()

    pages = PickerPage()
    response = pages.get_paginated_response(pages.paginate_queryset([], request))

    assert response.data["results"] == []
    assert request.data == {}
