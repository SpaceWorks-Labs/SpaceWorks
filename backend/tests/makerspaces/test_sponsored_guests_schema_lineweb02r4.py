"""Line-web-02-r4 F4: the sponsored-guests 200 documents the bare list and the page, as the route answers them."""
from django.urls import path
from drf_spectacular.generators import SchemaGenerator

from apps.makerspaces.views_guest_passes import SponsoredGuestsView

ROUTE = "/api/v1/member/makerspaces/{makerspace_id}/guest-passes/sponsored"


def _schema():
    return SchemaGenerator(patterns=[path("api/v1/member/makerspaces/<int:makerspace_id>/guest-passes/sponsored",
                                          SponsoredGuestsView.as_view())]).get_schema(request=None, public=True)


def test_sponsored_guests_200_is_a_one_of_of_list_and_page():
    document = _schema()
    operation = document["paths"][ROUTE]["get"]
    assert operation["operationId"] == "api_v1_member_makerspaces_guest_passes_sponsored_list"
    body = operation["responses"]["200"]["content"]["application/json"]["schema"]
    if "$ref" in body:
        body = document["components"]["schemas"][body["$ref"].rsplit("/", 1)[1]]
    members = body["oneOf"]
    assert {"type": "array", "items": {"$ref": "#/components/schemas/SponsorGuest"}} in members
    assert {"$ref": "#/components/schemas/SponsorGuestPage"} in members
