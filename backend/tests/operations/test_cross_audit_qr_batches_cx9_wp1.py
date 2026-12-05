"""CX9 WP1: exact caption/title bounds, frozen batches and private SVG ZIP content."""
import io
import zipfile
from xml.etree import ElementTree

import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from apps.operations.models import QrPrintBatch
from apps.operations.services_qr_assets import add_qr_to_batch
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_qr_print_batches,
              pytest.mark.area_qr_management]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("field,maximum", [("title", 200), ("label_text", 255)])
@pytest.mark.parametrize("extra", [0, 1])
def test_qr_title_and_caption_bounds_have_exact_field_refusals(native, field, maximum, extra):
    space, client, objects = object_world(native)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    batch = objects["batch"]
    url = reverse("qr-print-batches", args=[space.pk]) if field == "title" else reverse("qr-print-batch-items", args=[batch.pk])
    body = {field: "X" * (maximum + extra), "qr_code_id": qr.pk}
    before = snapshot()
    response = client.post(url, body, format="json")
    if extra:
        assert response.status_code == 400
        assert response.data == {field: [f"Ensure this field has no more than {maximum} characters."]}
        assert snapshot() == before
    else:
        assert response_pair(response) == (201, None)
        if field == "title":
            assert QrPrintBatch.objects.get(pk=response.data["id"]).title == body[field]
        else:
            assert batch.items.get().label_text == body[field]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("state", ["printed", "archived"])
def test_frozen_batch_item_refusal_is_exact_and_cannot_relabel(native, state):
    space, client, objects = object_world(native)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    batch = objects["batch"]
    add_qr_to_batch(batch, qr, "Original")
    QrPrintBatch.objects.filter(pk=batch.pk).update(status=state)
    before = snapshot()
    response = client.post(reverse("qr-print-batch-items", args=[batch.pk]),
        {"qr_code_id": qr.pk, "label_text": "Replacement"}, format="json")
    # Wave D, CENSUS-D10-4: frozen batches have a typed conflict body.
    assert response_pair(response) == (409, "invalid_transition")
    assert response.data == {"detail": "Only draft QR print batches can be modified.", "code": "invalid_transition"}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "create", "detail", "item", "download"])
@pytest.mark.parametrize("slug", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member",
    "handover+event_manager", "handover+inventory_manager"])
def test_batch_methods_have_exact_role_authority_and_no_denied_effect(native, operation, slug):
    from apps.audit.models import AuditLog
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
    space, _, objects = object_world(native)
    actor = staff_account(space, "wp1-batch-role", *slug.split("+"))
    client = role_client(actor, space, native, slug == "member")
    batch = objects["batch"]
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    add_qr_to_batch(batch, qr, "Retained meter")
    name = {"list": "qr-print-batches", "create": "qr-print-batches", "detail": "qr-print-batch-detail",
            "item": "qr-print-batch-items", "download": "qr-print-batch-download"}[operation]
    url = reverse(name, args=[space.pk if operation in {"list", "create"} else batch.pk])
    before, audit_count = snapshot(), AuditLog.objects.count()
    def call(target_url):
        if operation == "create":
            return client.post(target_url, {"title": "Role batch"}, format="json")
        return (client.post(target_url, {"qr_code_id": qr.pk, "label_text": "Changed"}, format="json")
                if operation == "item" else client.get(target_url))
    allowed = bool(set(slug.split("+")) & {"space_manager", "inventory_manager"})
    if not allowed:
        # 733 conceals batch IDs from web members. 734/1231 retain the native member's route-level 403.
        conceals_batch = slug == "member" and not native and operation in {"detail", "item", "download"}
        with no_domain_writes():
            response = call(url)
            if conceals_batch:
                missing_pk = batch.pk + 100_000
                assert not QrPrintBatch.objects.filter(pk=missing_pk).exists()
                missing = call(reverse(name, args=[missing_pk]))
        if conceals_batch:
            assert response_pair(response) == response_pair(missing) == (404, "not_found")
            assert response.content == missing.content
        else:
            # 593(1)/718 cover local staff without MANAGE_QR, including on the item POST.
            assert response_pair(response) == (403, "permission_denied")
        assert snapshot() == before
    else:
        response = call(url)
        assert response_pair(response) == (201 if operation in {"item", "create"} else 200, None)
        if operation == "create":
            assert QrPrintBatch.objects.get(pk=response.data["id"]).title == "Role batch"
            assert QrPrintBatch.objects.filter(makerspace=space).count() == 2
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audit_count:]) == ["qr_print_batch.created"]
        elif operation == "item":
            assert batch.items.get().label_text == "Changed"
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audit_count:]) == ["qr_print_batch.item_saved"]
        else:
            if operation == "download":
                assert response["Content-Type"] == "application/zip"
                with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                    assert archive.namelist() == ["01-retained-meter.svg"]
            elif operation == "detail":
                assert (response.data["id"], len(response.data["items"])) == (batch.pk, 1)
            else:
                assert [row["id"] for row in response.data["results"]] == [batch.pk]
            assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "create", "detail", "item", "download"])
@pytest.mark.parametrize("key", ["qr_print_batches", "loans.enabled"])
def test_nonempty_batch_and_caption_survive_off_and_restore_on_both_transports(native, operation, key):
    from tests.operations.route_support_cx11b_g4 import cycle, outsider, send
    space, client, objects = object_world(native)
    batch = objects["batch"]
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    item = add_qr_to_batch(batch, qr, "Retained caption")
    name = {"list": "qr-print-batches", "create": "qr-print-batches", "detail": "qr-print-batch-detail",
            "item": "qr-print-batch-items", "download": "qr-print-batch-download"}[operation]
    url = reverse(name, args=[space.pk if operation in {"list", "create"} else batch.pk])
    method, body = ("POST", {"qr_code_id": qr.pk, "label_text": "Retained caption"}) if operation == "item" else ("GET", {})
    if operation == "create":
        method, body = "POST", {"title": "New batch"}
    def check(response):
        stored = batch.items.get()
        assert (stored.pk, stored.qr_code_id, stored.label_text) == (item.pk, qr.pk, "Retained caption")
        if operation == "download":
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                assert archive.namelist() == ["01-retained-caption.svg"]
        elif operation == "detail":
            assert (response.data["id"], len(response.data["items"])) == (batch.pk, 1)
        elif operation == "list":
            assert [row["id"] for row in response.data["results"]] == [batch.pk]
        elif operation == "create":
            assert QrPrintBatch.objects.get(pk=response.data["id"]).title == "New batch"
            assert QrPrintBatch.objects.filter(makerspace=space).count() == 2
        else:
            assert response.data == {"id": item.pk}
    foreign = outsider(native)
    cycle(space, key, lambda: send(client, method, url, body), check,
          on=(201 if operation in {"item", "create"} else 200, None), refusal_key="qr_print_batches",
          audit=("qr_print_batch.item_saved",) if operation == "item" else ("qr_print_batch.created",) if operation == "create" else (),
          foreign=lambda: send(foreign, method, url, body), foreign_native=native)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_zip_download_is_repeatable_escapes_markup_and_never_changes_qrs_or_scans(native):
    space, client, objects = object_world(native)
    batch = objects["batch"]
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    label = '../../<script>alert("x")</script> & bench'
    add_qr_to_batch(batch, qr, label)
    before = snapshot()
    downloads = []
    for _ in range(2):
        response = client.get(reverse("qr-print-batch-download", args=[batch.pk]))
        assert response.status_code == 200
        assert response["Content-Type"] == "application/zip"
        assert response["Content-Disposition"] == f'attachment; filename="qr-batch-{batch.pk}.zip"'
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            assert archive.namelist() == ['01--------script-alert--x----script----bench.svg']
            svg = archive.read(archive.namelist()[0])
            root = ElementTree.fromstring(svg)
            assert root.find("{http://www.w3.org/2000/svg}text").text == label
            assert b"<script>" not in svg
            downloads.append(svg)
    assert downloads[0] == downloads[1]
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", ["asset_units", "containers", "devices", "member_accounts", "payments"])
def test_existing_label_zip_is_independent_of_optional_consumers(native, key):
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
    space, client, objects = object_world(native)
    batch = objects["batch"]
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    add_qr_to_batch(batch, qr, "Retained meter")
    url = reverse("qr-print-batch-download", args=[batch.pk])
    first = client.get(url)
    assert response_pair(first) == (200, None)
    before = snapshot()
    original = switch(space, key)
    with no_domain_writes():
        disabled = client.get(url)
    assert response_pair(disabled) == (200, None)
    with zipfile.ZipFile(io.BytesIO(disabled.content)) as archive:
        assert archive.namelist() == ["01-retained-meter.svg"]
        disabled_svg = archive.read(archive.namelist()[0])
    with zipfile.ZipFile(io.BytesIO(first.content)) as archive:
        assert disabled_svg == archive.read(archive.namelist()[0])
    assert snapshot() == before
    switch(space, key, original=original)
    with no_domain_writes():
        restored = client.get(url)
    assert response_pair(restored) == (200, None)
    assert batch.items.get().label_text == "Retained meter"
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "create", "detail", "item", "download"])
@pytest.mark.parametrize("status", ["restricted", "suspended"])
@pytest.mark.parametrize("disabled", [False, True], ids=["module_on", "module_off"])
def test_every_batch_method_refuses_account_status_before_switch_or_storage_work(native, operation, status, disabled):
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
    from tests.operations.route_support_cx11b_g4 import send
    space, _, objects = object_world(native)
    actor = staff_account(space, "wp1-batch-status", "space_manager")
    client = role_client(actor, space, native)
    actor.access_status = status
    actor.save(update_fields=["access_status"])
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    batch = objects["batch"]
    add_qr_to_batch(batch, qr, "Retained meter")
    if disabled:
        switch(space, "qr_print_batches")
    name = {"list": "qr-print-batches", "create": "qr-print-batches", "detail": "qr-print-batch-detail",
            "item": "qr-print-batch-items", "download": "qr-print-batch-download"}[operation]
    url = reverse(name, args=[space.pk if operation in {"list", "create"} else batch.pk])
    method = "POST" if operation in {"create", "item"} else "GET"
    body = {"title": "Attempted batch"} if operation == "create" else {"qr_code_id": qr.pk, "label_text": "Attempted caption"}
    before = snapshot()
    with no_domain_writes():
        response = send(client, method, url, body if method == "POST" else {})
    assert response_pair(response) == ((401, f"account_{status}") if native else (403, "permission_denied"))
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_batch_item_cannot_reference_a_foreign_qr_even_for_a_local_inventory_manager(native):
    from tests.return_helpers import make_space
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
    space, client, objects = object_world(native)
    foreign = make_space("wp1-batch-foreign-qr")
    product = make_product(foreign)
    qr = QrCode.objects.create(makerspace=foreign, target_type="product", target_id=product.pk)
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse("qr-print-batch-items", args=[objects["batch"].pk]),
            {"qr_code_id": qr.pk, "label_text": "Foreign label"}, format="json")
    assert response_pair(response) == (404, "not_found")
    assert snapshot() == before
