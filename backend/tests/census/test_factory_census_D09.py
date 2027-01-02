"""Exercise the shared factory through real browser and native HTTP writes.

These are partial HTTP proofs. A successful generated request must precede each
hostile probe; a permission/module/missing-object response cannot certify input.
The universal complete-corpus guard remains separate and strict.
"""
import json

import pytest

from apps.admin_api.views_inventory_products import InventoryDetailView, InventoryListCreateView
from apps.audit.models import AuditLog
from apps.boxes.models import Box
from apps.inventory.models import Category, InventoryAsset, InventoryProduct
from tests.census.adapters.d09_factory import prepare_operation, seeded_world
from tests.census.corpus_census_D09 import ROOT_CORPUS
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.input_inventory_census_D09 import operations

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_api_contract]
# Oracles attach to controller identity, never a hard-coded URL or request body.
ORACLES = {(InventoryListCreateView, "POST"): (201, "inventory.created"),
           (InventoryDetailView, "PATCH"): (200, "inventory.updated")}
FACTORY_WRITES = tuple(op for op in operations()
                       if (getattr(op.callback, "cls", None), op.method) in ORACLES)
PARTIAL_FACTORY_KEYS = frozenset(op.key for op in FACTORY_WRITES)


@pytest.fixture
def world():
    with seed_context(transactional=True):
        yield seeded_world()


def domain_rows():
    return {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (Box, Category, InventoryAsset, InventoryProduct)}


def field_codes(value):
    if isinstance(value, dict):
        return {name: field_codes(item) for name, item in value.items()}
    if isinstance(value, list):
        return [field_codes(item) for item in value]
    return value.code


def assert_valid_baseline(prepared, operation, world):
    status, action = ORACLES[getattr(operation.callback, "cls"), operation.method]
    previous = set(AuditLog.objects.values_list("pk", flat=True))
    response = prepared.send()
    assert (response.status_code, response.data.get("code")) == (status, None), response.data
    assert response.data["makerspace"] == world.space.pk
    emitted = AuditLog.objects.exclude(pk__in=previous).order_by("pk")
    assert list(emitted.values_list("action", "actor_id", "makerspace_id")) == [
        (action, world.actor.pk, world.space.pk)]
    return response


@pytest.mark.parametrize("operation", FACTORY_WRITES, ids=lambda op: op.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_factory_generates_a_full_valid_body_and_real_authenticated_write(operation, transport, world):
    prepared = prepare_operation(operation, world, transport=transport)
    assert prepared.serializer.partial is False
    assert prepared.serializer.is_valid() is True
    response = assert_valid_baseline(prepared, operation, world)
    stored = InventoryProduct.objects.get(pk=response.data["id"])
    assert stored.name == prepared.body["name"]
    assert stored.makerspace_id == world.space.pk


@pytest.mark.parametrize("operation", FACTORY_WRITES, ids=lambda op: op.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("payload", ROOT_CORPUS, ids=lambda case: case[0])
def test_factory_roots_are_typed_refusals_without_domain_or_audit_writes(operation, transport, payload, world):
    from django.core.cache import cache

    prepared = prepare_operation(operation, world, transport=transport)
    assert_valid_baseline(prepared, operation, world)
    previous, audits = domain_rows(), list(AuditLog.objects.order_by("pk").values())
    label, value = payload
    cache.clear()
    response = prepared.world.client.generic(operation.method, prepared.url,
        json.dumps(value, ensure_ascii=False).encode("utf-8"), content_type="application/json")
    assert response.status_code == 400
    assert field_codes(response.data) == {"non_field_errors": ["null" if label == "null" else "invalid"]}
    assert domain_rows() == previous
    assert list(AuditLog.objects.order_by("pk").values()) == audits


def test_factory_registry_still_targets_live_write_controllers():
    assert FACTORY_WRITES
    assert {(getattr(op.callback, "cls"), op.method) for op in FACTORY_WRITES} == set(ORACLES)
    assert len(PARTIAL_FACTORY_KEYS) == len(FACTORY_WRITES)
