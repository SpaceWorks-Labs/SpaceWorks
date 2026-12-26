"""Decision 572: the resolver, not a copied route list, drives import probes."""
import io
from functools import lru_cache

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.admin_api.models import BulkImportJob
from apps.admin_api.urls_inventory import urlpatterns
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.makerspaces.capability_definitions import FEATURES
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_helpers import MODULE_KEYS, _methods, live_space
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.route_support_cx11b_g4 import outsider, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_bulk_import]
CASES = {
    ("inventory-import-preview", "POST"): "preview",
    ("inventory-import-apply", "POST"): "apply",
    ("inventory-import-sheet", "POST"): "sheet",
    ("inventory-import-jobs", "POST"): "enqueue",
    ("inventory-import-job-detail", "GET"): "detail",
}
ROW = {"name": "أداة 🔧", "total_quantity": 2, "available_quantity": 2}


@lru_cache(maxsize=1)
def operations():
    return tuple(sorted((entry.name, method) for entry in urlpatterns
        if "/inventory/import/" in "/" + str(entry.pattern)
        for method in _methods(entry.callback)))


def test_every_live_import_operation_has_an_effect_case():
    assert set(operations()) == set(CASES), "New import operation needs every census probe"
    assert {key for key, feature in FEATURES.items() if feature.parent_module == "bulk_import"} == set()


def domain():
    return {"domain": snapshot(), "jobs": list(BulkImportJob.objects.order_by("pk").values())}


@pytest.fixture
def import_world(native, monkeypatch):
    space = live_space("r3d-import", MODULE_KEYS)
    actor = staff_account(space, "r3d-import-manager", "inventory_manager")
    client = role_client(actor, space, native)
    job = BulkImportJob.objects.create(makerspace=space, actor=actor, mode="preview", rows=[ROW])
    # Only broker dispatch is replaced; the worker is exercised separately.
    dispatched = []
    monkeypatch.setattr("apps.admin_api.views_bulk.dispatch", lambda task, pk: dispatched.append(pk))
    return space, actor, client, job, dispatched


def request(client, operation, space, job):
    name, method = operation
    kwargs = {"makerspace_id": space.pk}
    if CASES[operation] == "detail":
        kwargs["job_id"] = job.pk
    body = {"mode": "apply", "rows": [ROW]}
    fmt = "json"
    if CASES[operation] == "sheet":
        book = openpyxl.Workbook()
        book.active.append(list(ROW))
        book.active.append(list(ROW.values()))
        buffer = io.BytesIO()
        book.save(buffer)
        book.close()
        body = {"file": SimpleUploadedFile("../أداة.xlsx", buffer.getvalue())}
        fmt = "multipart"
    return getattr(client, method.lower())(reverse(name, kwargs=kwargs), body, format=fmt)


def success(client, operation, space, job):
    kind = CASES[operation]
    before = domain()
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    response = request(client, operation, space, job)
    assert response_pair(response) == (201 if kind == "enqueue" else 200, None)
    if kind == "preview":
        assert response.data["summary"] == {"create": 1, "update": 0, "errors": 0, "warnings": 0, "total": 1}
        assert domain() == before
    elif kind == "apply":
        assert (response.data["applied"], response.data["created"], response.data["updated"]) == (True, 1, 0)
        assert list(InventoryProduct.objects.filter(makerspace=space).values_list(
            "name", "total_quantity", "available_quantity")) == [(ROW["name"], 2, 2)]
    elif kind == "sheet":
        assert response.data == {"rows": [ROW]}
    elif kind == "detail":
        assert (response.data["id"], response.data["status"], response.data["mode"]) == (job.pk, "pending", "preview")
        assert domain() == before
    else:
        queued = BulkImportJob.objects.get(pk=response.data["id"])
        assert (queued.makerspace_id, queued.rows, queued.status, queued.mode) == (space.pk, [ROW], "pending", "apply")
        assert InventoryProduct.objects.filter(makerspace=space).count() == 0
    expected = {"apply": ["inventory.bulk_imported"], "sheet": ["inventory.bulk_import_sheet_read"]}.get(kind, [])
    assert list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", flat=True)) == expected
    return response


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["bulk_import", "loans.enabled"])
def test_every_import_operation_off_restored_and_retained(import_world, key):
    space, _, client, job, dispatched = import_world
    original = switch(space, key)
    before = domain()
    for operation in operations():
        with no_domain_writes():
            response = request(client, operation, space, job)
        assert response_pair(response) == (404, "module_disabled")
        assert response.data["module"] == "bulk_import"
        assert domain() == before
    assert dispatched == []
    switch(space, key, original=original)
    assert domain() == before
    for operation in operations():
        with rolled_back():
            success(client, operation, space, job)
    assert domain() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
def test_every_import_operation_every_builtin_role(import_world, native, role):
    space, _, _, job, _ = import_world
    actor = staff_account(space, "r3d-role", role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    for operation in operations():
        with rolled_back():
            if "edit_inventory" in role.granted_actions:
                success(client, operation, space, job)
            else:
                before = domain()
                with no_domain_writes():
                    response = request(client, operation, space, job)
                # A plain web member has no staff standing here: the space is not there for them.
                assert response_pair(response) == (
                    (403, "permission_denied") if native or role.slug != "member" else (404, "not_found"))
                assert domain() == before


@pytest.mark.parametrize("native", [False, True])
def test_every_import_operation_foreign_scope_before_switch_disclosure(import_world, native):
    space, _, _, job, _ = import_world
    foreign = outsider(native)
    for disabled in (False, True):
        if disabled:
            switch(space, "bulk_import")
        before = domain()
        for operation in operations():
            with no_domain_writes():
                response = request(foreign, operation, space, job)
            assert response_pair(response) == ((403, "permission_denied") if native else (404, "not_found"))
            assert domain() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["member_accounts", "membership", "public_inventory"])
def test_every_import_operation_optional_account_and_public_consumers(import_world, key):
    space, _, client, job, _ = import_world
    original = switch(space, key)
    for operation in operations():
        with rolled_back():
            success(client, operation, space, job)
    switch(space, key, original=original)
    for operation in operations():
        with rolled_back():
            success(client, operation, space, job)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("state", ["restricted", "suspended", "inactive"])
def test_every_import_operation_rejects_account_status_before_switch(import_world, native, state):
    space, actor, client, job, _ = import_world
    if state == "inactive":
        actor.is_active = False
        actor.save(update_fields=["is_active"])
    else:
        actor.access_status = state
        actor.save(update_fields=["access_status"])
    for disabled in (False, True):
        if disabled:
            switch(space, "bulk_import")
        before = domain()
        for operation in operations():
            with no_domain_writes():
                response = request(client, operation, space, job)
            if native:
                expected = (401, "user_inactive" if state == "inactive" else "account_" + state)
            else:
                expected = (403, "permission_denied")
            assert response_pair(response) == expected
            assert domain() == before
