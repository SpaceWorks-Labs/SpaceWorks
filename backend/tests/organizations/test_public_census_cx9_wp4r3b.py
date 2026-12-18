"""All anonymous organization projections obey review, activity and publication fences."""
from functools import lru_cache

import pytest
from django.core.cache import cache
from django.urls import get_resolver, reverse
from rest_framework.permissions import AllowAny
from rest_framework.test import APIClient

from apps.events.models import EventOrganizer
from apps.organizations.models import Organization, OrganizationMakerspace
from tests.modules.switch_matrix_helpers import _methods, _walk
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.organizations.test_authority_census_cx9_wp4r3b import retained
from tests.organizations.test_public_directory import event, host, organization

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations]
PUBLIC = {"public-organization-directory", "public-organization-detail",
          "public-organization-events", "public-organization-makerspaces"}
DETAIL_FIELDS = {"slug", "name", "description", "website", "logo_url", "catalogue_links",
                 "collections", "canonical_url", "plans", "home_space", "workspace"}


@lru_cache(maxsize=1)
def routes():
    return tuple(entry for template, entry in _walk(get_resolver().url_patterns)
                 if template.startswith("api/") or template.startswith("api/v1/"))


def public_operations():
    result = []
    for entry in routes():
        cls = getattr(entry.callback, "cls", None)
        if cls is not None and cls.__module__.startswith("apps.organizations.") and any(
                issubclass(p, AllowAny) for p in cls.permission_classes):
            result.extend((entry, method) for method in sorted(_methods(entry.callback)))
    return result


def test_public_url_census_has_a_reviewed_case_for_every_projection():
    assert {(entry.name, method) for entry, method in public_operations()} == {(name, "GET") for name in PUBLIC}


def fetch(client, entry, org, missing=False):
    kwargs = {"slug": "missing-census-organization" if missing else org.slug} if entry.pattern.converters else {}
    cache.clear()
    with no_domain_writes():
        return client.get(reverse(entry.name, kwargs=kwargs))


@pytest.mark.parametrize("state", Organization.ReviewStatus.values)
@pytest.mark.parametrize("flag", ["is_active", "public_profile_enabled"])
def test_every_public_projection_conceals_each_closed_standing_and_restores_exact_payload(state, flag, settings):
    settings.ORGANIZATION_PUBLIC_DIRECTORY_ENABLED = True
    # require_scope rejects unknown Hosts, including APIClient's default testserver.
    settings.PUBLIC_APP_BASE_URL = "http://localhost:5000"
    org = organization()
    org.is_discoverable = True
    org.save(update_fields=["is_discoverable"])
    space = host("public-census-host")
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    scheduled = event(space, "Public census workshop")
    EventOrganizer.objects.create(event=scheduled, organization=org)
    client = APIClient(HTTP_HOST="localhost:5000")
    for entry, method in public_operations():
        assert (entry.name, method) in {(name, "GET") for name in PUBLIC}
        before = retained()
        on = fetch(client, entry, org)
        assert (on.status_code, on.data.get("code")) == (200, None), entry.name
        if entry.name == "public-organization-detail":
            assert set(on.data) == DETAIL_FIELDS
            assert (on.data["name"], on.data["slug"]) == (org.name, org.slug)
        if entry.name == "public-organization-directory":
            assert on.data["count"] == 1
            assert [row["slug"] for row in on.data["results"]] == [org.slug]
            assert set(on.data["results"][0]) == {"name", "slug", "description", "logo_url", "canonical_url"}
        assert retained() == before
        # Each registry standing is tested with the flag on, then independently with it off.
        for enabled in (True, False):
            Organization.objects.filter(pk=org.pk).update(review_status=state, **{flag: enabled})
            closed = retained()
            response = fetch(client, entry, org)
            hidden = state != "approved" or not enabled
            if not hidden:
                assert (response.status_code, response.data) == (200, on.data)
            elif entry.name == "public-organization-directory":
                assert (response.status_code, response.data) == (
                    200, {"count": 0, "next": None, "previous": None, "results": []})
            else:
                missing = fetch(client, entry, org, missing=True)
                assert (response.status_code, response.data["code"]) == (404, "not_found")
                assert (response.status_code, response.data) == (missing.status_code, missing.data)
            assert retained() == closed
        Organization.objects.filter(pk=org.pk).update(review_status="approved", **{flag: True})
        restored = fetch(client, entry, org)
        assert (restored.status_code, restored.data) == (200, on.data)
        assert retained() == before
