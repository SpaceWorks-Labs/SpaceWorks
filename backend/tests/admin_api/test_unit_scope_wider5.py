"""unit-scope-wider-5 F3 (decision 2297): whole-space settings and shared chat tests refuse a unit-limited manager."""
import pytest
from django.urls import reverse

from tests.admin_api.test_member_scope_b15 import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_whole_space_settings_and_shared_chat_tests_are_refused():
    world = World("w5-f3")
    world.space.enabled_modules = sorted({*world.space.enabled_modules, "stocktake"})
    world.space.save(update_fields=["enabled_modules"])
    # Not `features_on`: that helper only names membership features, and a switched-off one answers 404 first.
    world.space.refresh_from_db()
    world.space.enabled_features = sorted({*world.space.enabled_features, "stocktake.discipline"})
    world.space.save(update_fields=["enabled_features"])
    space = {"makerspace_id": world.space.pk}
    calls = (
        ("patch", reverse("admin-event-money-settings", kwargs=space), {"expected_version": 0}),
        ("put", reverse("admin-makerspace-legal-page", kwargs={**space, "slug": "privacy"}), {"markdown": "x"}),
        ("put", reverse("stocktake-policy", kwargs=space), {}),
        ("post", reverse("delivery-test", kwargs=space), {"destination_id": 1}),
    )
    lead = authenticated_client(world.lead)
    for method, url, body in calls:
        response = getattr(lead, method)(url, body, format="json")
        assert (response.status_code, response.data.get("code")) == (403, "unit_scope_forbids"), url
    boss = authenticated_client(world.boss)
    for method, url, body in calls:
        assert getattr(boss, method)(url, body, format="json").data.get("code") != "unit_scope_forbids", url
