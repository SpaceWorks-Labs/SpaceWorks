"""backend-B15-r2 F2, F3, F9 (decision 2251)."""
import pytest
from django.urls import reverse

from apps.inventory.models import Category
from apps.makerspaces.models import ImportedMember
from tests.admin_api.test_member_scope_b15 import World
from tests.groupings.test_groupings_scope import World as GroupedWorld
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_creating_a_category_in_another_space_answers_like_an_unused_one():
    mine, other = World("b15r2-mine"), World("b15r2-other")
    Category.objects.create(makerspace=other.space, name="Tools", slug="tools")
    client = authenticated_client(mine.boss)

    def post(space_id):
        url = reverse("admin-categories", kwargs={"makerspace_id": space_id})
        response = client.post(url, {"name": "Tools", "slug": "tools"}, format="json")
        return response.status_code, response.data

    assert post(other.space.pk) == post(other.space.pk + 100000)


def test_a_grouping_limited_importer_cannot_name_a_unit():
    from apps.admin_api.bulk_import_members_units import resolve_import_unit
    from rest_framework.exceptions import PermissionDenied

    world = GroupedWorld()
    world.scope_lead(world.north)
    with pytest.raises(PermissionDenied):
        resolve_import_unit(world.lead, world.space, 1, False)
    assert not ImportedMember.objects.exists()


def test_delivery_logs_and_blocked_addresses_are_whole_space():
    world = World("b15r2-mail")
    space = {"makerspace_id": world.space.pk}
    calls = (("get", reverse("delivery-log-list", kwargs=space), None),
             ("post", reverse("delivery-log-retry", kwargs={**space, "kind": "email", "pk": 1}), {"generation": 0}),
             ("get", reverse("email-suppression-list", kwargs=space), None),
             ("post", reverse("email-suppression-list", kwargs=space), {"address": "a@example.test", "reason": "manual"}),
             ("delete", reverse("email-suppression-delete", kwargs={**space, "pk": 1}), None))
    lead = authenticated_client(world.lead)
    for method, url, body in calls:
        response = getattr(lead, method)(url, body, format="json")
        assert (response.status_code, response.data.get("code")) == (403, "unit_scope_forbids"), url
    assert authenticated_client(world.boss).get(calls[0][1]).status_code == 200


def test_a_limited_leads_preview_without_a_unit_is_refused_and_the_dashboard_counts_no_mail():
    from django.core.files.uploadedfile import SimpleUploadedFile

    world = World("b15r2-preview")
    lead = authenticated_client(world.lead)
    upload = SimpleUploadedFile("m.csv", b"Name,Email\nA,a@example.test\n", content_type="text/csv")
    response = lead.post(world.url("admin-member-import-preview"), {"file": upload}, format="multipart")
    assert (response.status_code, response.data.get("code")) == (403, "unit_scope_forbids")
    reviews = authenticated_client(world.boss).get(world.url("admin-member-import-reviews"))
    assert (reviews.status_code, reviews.data["count"], reviews.data["results"]) == (200, 0, [])
