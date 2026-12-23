"""Merge previews account for occupied staff slots regardless of their status."""

import pytest

from apps.accounts.account_merge_preview import build
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.merge_helpers import person, space


@pytest.mark.django_db
def test_revoked_survivor_staff_slot_keeps_source_role_on_shell():
    tenant = space("merge-preview-revoked")
    survivor = person("merge-preview-survivor")
    source = person("merge-preview-source")
    grant_staff_role(survivor, tenant, role_slug="inventory_manager", status="revoked")
    grant_staff_role(source, tenant, role_slug="inventory_manager")

    preview = build(survivor, source)

    assert preview["privilege_diff"] == {
        "roles_gained": [],
        "duplicate_staff_rows": [{
            "makerspace": {"id": tenant.pk, "slug": tenant.slug, "name": tenant.name},
            "roles": ["inventory_manager"],
        }],
        "roles_withheld": [],
        "authority_withheld": False,
    }
    assert preview["grace_opens"] is False
    assert {"model": "makerspaces.MakerspaceMembership", "field": "user_id", "kept_on_shell": 1} in preview["conflicts"]
