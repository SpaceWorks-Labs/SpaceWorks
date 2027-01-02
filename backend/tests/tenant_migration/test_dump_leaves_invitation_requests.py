"""An invitation request names no account, so a dump carries none and tells the staff who make it how many stay."""
from types import SimpleNamespace

import pytest
from django.contrib import admin

from apps.encryption.preparation import prepare_tenants
from apps.makerspaces.models import InvitationRequest, Makerspace
from apps.tenant_migration.models import TenantDumpCapture
from apps.tenant_migration.tenant_dump_model_catalog import FIRST_PARTY_MODEL_RULES
from apps.tenant_migration.tenant_dump_source_projection import project_makerspace_source
from apps.tenant_migration.tenant_dump_types import ModelDisposition


@pytest.mark.django_db
def test_the_summary_counts_the_requests_of_this_space_only():
    """Needs PostgreSQL."""
    space, other = (Makerspace.objects.create(name=name, slug=f"leads-{name}") for name in ("here", "there"))
    for place in (space, space, other):
        with prepare_tenants((place.pk,)):
            InvitationRequest.objects.create(makerspace=place, name="Curious", email="curious@example.test")
    projection = project_makerspace_source(space.pk, capture_id="leads")
    assert "makerspaces.InvitationRequest" not in projection.rows
    assert projection.left_behind == {"invitation_requests": 2, "alert_rooms": []}


def test_the_table_stays_empty_in_the_dump():
    assert FIRST_PARTY_MODEL_RULES["makerspaces.InvitationRequest"].disposition is ModelDisposition.DROP


@pytest.mark.parametrize("manifest,shown", [({"left_behind": {"invitation_requests": 0}}, 0), ({}, "-")])
def test_the_page_of_a_dump_shows_the_number(manifest, shown):
    page = admin.site._registry[TenantDumpCapture]
    assert "invitation_requests_left_behind" in page.readonly_fields
    assert page.invitation_requests_left_behind(SimpleNamespace(manifest=manifest)) == shown
