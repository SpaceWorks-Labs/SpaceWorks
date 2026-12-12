"""Space-pack route/section census, including both POST semantics and role scope."""
from copy import deepcopy
from functools import lru_cache

import pytest
from django.urls import reverse

from apps.admin_api.urls_makerspaces import urlpatterns
from apps.audit.models import AuditLog
from apps.data_export.space_pack_configuration import SECTIONS
from apps.inventory.models import InventoryProduct
from apps.makerspaces.capability_definitions import FEATURES
from apps.makerspaces.models import SpacePackProfile
from apps.makerspaces.module_registry import core_module_keys
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.makerspaces.space_pack_export import export_pack
from apps.makerspaces.space_pack_format import seal
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_helpers import _methods
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.route_support_cx11b_g4 import outsider, snapshot
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import authenticated_client, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_staff_admin, pytest.mark.area_bulk_import]
CASES = {("admin-space-pack", "GET"): ("export",),
         ("admin-space-pack", "POST"): ("preview", "apply"),
         ("admin-space-pack-profiles", "GET"): ("profiles",),
         ("admin-space-pack-profiles", "POST"): ("save_profile",)}


@lru_cache(maxsize=1)
def operations():
    return tuple(sorted((entry.name, method) for entry in urlpatterns
        if "space-pack" in str(entry.pattern)
        for method in _methods(entry.callback)))


def test_all_pack_methods_and_staff_capability_children_have_cases():
    assert set(operations()) == set(CASES)
    assert "staff_admin" in core_module_keys(), "A newly optional console needs its own removal census"
    assert {key for key, feature in FEATURES.items() if feature.parent_module == "staff_admin"} == {
        "loans.enabled", "packs.import"}


@pytest.fixture
def pack_world(native):
    space, client, _ = object_world(native)
    actor = staff_account(space, "r3d-pack-owner", "space_manager")
    client = role_client(actor, space, native)
    item = make_product(space, name="Pack tool 🔧", total_quantity=4, available_quantity=2, issued_quantity=2)
    pack = export_pack(actor, space)
    config = deepcopy(pack["configuration"])
    config["item_templates"][0]["description"] = "نص جديد 🔧"
    return space, actor, client, item, pack, seal(config)


def command(client, space, mode, pack, checksum=None):
    profile = mode in {"profiles", "save_profile"}
    url = reverse("admin-space-pack-profiles") if profile else reverse("admin-space-pack", args=[space.pk])
    if mode in {"export", "profiles"}:
        return client.get(url)
    body = {"name": "Reusable configuration", "pack": pack} if profile else {
        "pack": pack, "dry_run": mode != "apply", "base_checksum": checksum or "0" * 64}
    return client.post(url, body, format="json")


@pytest.mark.parametrize("native", [False, True])
def test_every_tenant_pack_semantic_off_restores_configuration_and_physical_history(pack_world):
    space, _, client, item, original_pack, changed = pack_world
    for operation in operations():
        if operation[0] != "admin-space-pack":
            continue
        for mode in CASES[operation]:
            before = snapshot()
            original = switch(space, "packs.import")
            with no_domain_writes():
                response = command(client, space, mode, changed)
            assert response_pair(response) == (404, "feature_disabled")
            assert response.data["feature"] == "packs.import"
            assert snapshot() == before
            switch(space, "packs.import", original=original)
            assert snapshot() == before
            with rolled_back():
                ids = set(AuditLog.objects.values_list("pk", flat=True))
                if mode == "apply":
                    preview = command(client, space, "preview", changed)
                    assert response_pair(preview) == (200, None)
                    response = command(client, space, mode, changed, preview.data["base_checksum"])
                    assert response_pair(response) == (200, None)
                    assert response.data["applied"] is True
                    item.refresh_from_db()
                    assert (item.description, item.total_quantity, item.available_quantity, item.issued_quantity) == (
                        "نص جديد 🔧", 4, 2, 2)
                    assert list(AuditLog.objects.exclude(pk__in=ids).order_by("pk").values_list("action", flat=True)) == [
                        "makerspace.updated", "makerspace.pack_configuration_updated", "makerspace.space_pack_applied"]
                else:
                    response = command(client, space, mode, original_pack)
                    assert response_pair(response) == (200, None)
                    if mode == "export":
                        assert response.data == original_pack
                    else:
                        assert response.data["applied"] is False
                    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
def test_every_pack_method_enforces_builtin_role_and_platform_profile_boundary(pack_world, native, role):
    space, _, _, _, pack, _ = pack_world
    actor = staff_account(space, "r3d-pack-role", role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    for operation in operations():
        for mode in CASES[operation]:
            if role.slug == "space_manager" and operation[0] == "admin-space-pack":
                # Successful apply is separately proven; without preview it has its own exact refusal.
                expected = (400, "pack_preview_required") if mode == "apply" else (200, None)
            else:
                # 593/1069: staff standing without MANAGE_MAKERSPACE is 403; a member (no staff standing) stays
                # concealed as 404 in the browser profile and gets 403 on the native one.
                expected = ((403, "permission_denied") if operation[0].endswith("profiles") or
                    role.slug != "member" or native else (404, "not_found"))
            before = snapshot()
            with no_domain_writes():
                response = command(client, space, mode, pack, checksum="") if mode != "apply" else client.post(
                    reverse("admin-space-pack", args=[space.pk]), {"pack": pack, "dry_run": False}, format="json")
            assert response_pair(response) == expected
            assert snapshot() == before


@pytest.mark.parametrize("native", [False, True])
def test_tenant_pack_outsider_is_concealed_before_disabled_capability(pack_world, native):
    space, _, _, _, pack, _ = pack_world
    foreign = outsider(native)
    for disabled in (False, True):
        if disabled:
            switch(space, "packs.import")
        for operation in operations():
            if operation[0] != "admin-space-pack":
                continue
            for mode in CASES[operation]:
                before = snapshot()
                with no_domain_writes():
                    response = command(foreign, space, mode, pack)
                assert response_pair(response) == ((403, "permission_denied") if native else (404, "not_found"))
                assert snapshot() == before


@pytest.mark.parametrize("native", [False])
def test_every_platform_profile_method_is_independent_of_tenant_switch(pack_world):
    space, _, _, _, pack, _ = pack_world
    client = authenticated_client(superadmin("r3d-pack-platform"))
    switch(space, "packs.import")
    for operation in operations():
        if operation[0] != "admin-space-pack-profiles":
            continue
        mode = CASES[operation][0]
        ids = set(AuditLog.objects.values_list("pk", flat=True))
        response = command(client, space, mode, pack)
        assert response_pair(response) == (201 if mode == "save_profile" else 200, None)
        if mode == "save_profile":
            assert SpacePackProfile.objects.get(pk=response.data["id"]).pack == pack
        else:
            assert response.data["results"] == []
        assert list(AuditLog.objects.exclude(pk__in=ids).values_list("action", flat=True)) == (
            ["platform.space_pack_profile_saved"] if mode == "save_profile" else [])


@pytest.mark.parametrize("native", [False, True])
def test_every_configuration_section_refuses_unknown_fields_without_partial_apply(pack_world):
    space, _, client, _, pack, _ = pack_world
    for section, definition in SECTIONS.items():
        with rolled_back():
            config = deepcopy(pack["configuration"])
            if definition.identity:
                config[section] = [{"cx9_unreviewed_field": "<script>🔧</script>"}]
            else:
                config[section] = {"cx9_unreviewed_field": "<script>🔧</script>"}
            before = snapshot()
            response = command(client, space, "preview", seal(config))
            assert response_pair(response) == (400, "invalid_pack_fields"), section
            assert snapshot() == before
