"""Real resolver operations and small shared worlds for decision 572's QR census."""
from functools import lru_cache

from django.urls import get_resolver, reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.inventory.models import Category, InventoryAsset, InventoryProduct
from apps.inventory.models_watch import InventoryWatch
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from tests.modules.switch_matrix_helpers import MODULE_KEYS, _methods, _walk, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_product
from tests.accounts.account_factories import make_staff


@lru_cache(maxsize=None)
def operations(owner):
    """Include aliases and every advertised method; discovery runs once per process."""
    found = set()
    for template, entry in _walk(get_resolver().url_patterns):
        cls = getattr(entry.callback, "cls", None)
        module = getattr(cls, "__module__", "")
        path = "/" + template.lstrip("^")
        selected = {
            "qr": "/admin/qr/" in path or module in {"apps.boxes.api_views_qr", "apps.boxes.api_views_external"},
            # Device label commands have their own device-route registry and are
            # cross-module consumers, rather than batch CRUD (see the report).
            "batch": module == "apps.operations.views_qr_batches" or (
                "/qr-print-batches" in path and not module.startswith("apps.devices.")),
            "public": module == "apps.inventory.views_watch" or (
                "/public/" in path and "/inventory/" in path),
            "history": module == "apps.admin_api.views_qr_history" or path.endswith("/qr-history"),
        }[owner]
        if selected:
            found.update((entry.name, method) for method in _methods(entry.callback))
    assert found, owner
    return tuple(sorted(found))


QR_CASES = {
    ("qr-boxes", "POST"), ("qr-containers", "POST"), ("qr-tools", "POST"),
    ("qr-external-assign", "POST"), ("qr-resolve", "POST"), ("qr-scan", "POST"),
    ("qr-print", "GET"), ("qr-revoke", "POST"), ("qr-rebind-target", "POST"),
}
BATCH_CASES = {
    ("qr-print-batches", "GET"), ("qr-print-batches", "POST"),
    ("qr-print-batch-detail", "GET"), ("qr-print-batch-items", "POST"), ("qr-print-batch-items-bulk", "POST"),
    ("qr-print-batch-download", "GET"), ("asset-generate", "POST"), ("asset-qr", "POST"),
}
PUBLIC_CASES = {
    ("public-inventory", "GET"), ("public-inventory-detail", "GET"),
    ("public-inventory-categories", "GET"),
    ("public-inventory-watch", "GET"), ("public-inventory-watch", "POST"), ("public-inventory-watch", "DELETE"),
}


def rows():
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in (
        Box, BoxScan, QrCode, QrScanEvent, Category, InventoryProduct, InventoryAsset, InventoryWatch,
        QrPrintBatch, QrPrintBatchItem, AuditLog)}


def world(native):
    space = live_space("cx9-r3c", MODULE_KEYS)
    space.public_site_enabled = True
    space.save(update_fields=["public_site_enabled"])
    actor = make_staff(space, username="cx9-r3c-manager", email="r3c-manager@example.test", access_status="active")
    product = make_product(space, name="Meter")
    target = make_product(space, name="Replacement")
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    return space, actor, client_for(actor, space, native), product, target, qr


def qr_request(operation, space, product, target, qr):
    name, method = operation
    body = {"makerspace_id": space.pk}
    kwargs = {}
    if name in {"qr-boxes", "qr-containers"}:
        body["label"] = "Bac Ω <script>"
    elif name == "qr-tools":
        body["product_id"] = target.pk
    elif name == "qr-external-assign":
        body.update(product_id=target.pk, value="Legacy-Ω-42")
    elif name in {"qr-resolve", "qr-scan"}:
        body.update(payload=qr.payload, context="inventory_check")
    else:
        kwargs["pk"] = qr.pk
        if name == "qr-rebind-target":
            body = {"target_type": "product", "target_id": target.pk}
    return method, reverse(name, kwargs=kwargs), body


def actions(after):
    return list(AuditLog.objects.filter(pk__gt=after).order_by("pk").values_list("action", flat=True))


def audit_cursor():
    return AuditLog.objects.order_by("pk").values_list("pk", flat=True).last() or 0


def peer_client(client):
    """Independent caller carrying the same already-verified fixture session/grant."""
    peer = APIClient()
    peer.cookies.update(client.cookies)
    peer.credentials(**client._credentials)
    # Browser fixture sessions use DRF's forced token, backed by the real sid/MFA
    # records. Headers alone would silently turn the second browser into anonymous.
    actor = getattr(client.handler, "_force_user", None)
    if actor is not None:
        peer.force_authenticate(user=actor, token=client.handler._force_token)
    return peer
