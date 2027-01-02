"""Live JSON grammars and nested/finite peers must construct real decoder inputs.

This is constructor/decoder proof only; the HTTP join still requires a complete
operation case. Unsupported documents remain named failures, never xfails.
"""
import json
from copy import deepcopy

import pytest
from rest_framework import serializers as s

from tests.census.adapters.d09_construction import field_candidates
from tests.census.adapters.d09_documents import candidates, declaration, grammar
from tests.census.adapters.d09_factory import seeded_world
from tests.census.adapters.d09_worlds import DomainWorlds
from tests.census.completion_inventory_census_D09 import document_fields, family
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.input_inventory_census_D09 import input_fields, instantiate, operations
from tests.modules.switch_matrix_object_helpers import rolled_back

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
DOCUMENTS, DISCOVERY_GAPS = document_fields()


@pytest.fixture
def worlds():
    with seed_context(transactional=True):
        yield DomainWorlds(seeded_world())


@pytest.mark.parametrize("case", DOCUMENTS, ids=lambda case: f"{case[0].key}::{case[1]}::{case[2]}")
def test_declared_document_has_a_grammar_witness_accepted_by_its_actual_field(case, worlds):
    operation, _variant, path, schema = case
    world = worlds.for_operation(operation)
    with rolled_back():
        root = instantiate(schema, context={"makerspace": world.space, "space": world.space})
        fields = dict(input_fields(root))
        field = fields[path]
        assert isinstance(field, s.JSONField) and declaration(field) is not None
        if grammar(field) is not None:
            assert candidates(grammar(field), path), (operation.key, path)
        values = field_candidates(field, world, path)
        assert values, (operation.key, path, "No domain-valid document; this remains a named gap")
        for value in values:
            decoded = field.run_validation(deepcopy(value))
            assert json.loads(json.dumps(decoded)) == decoded


def test_document_discovery_retains_every_mount_and_named_discovery_failure():
    live = {operation.key for operation in operations()}
    assert DOCUMENTS, "Declared JSON document family disappeared"
    assert {operation.key for operation, _index, _path, _schema in DOCUMENTS} <= live
    assert set(DISCOVERY_GAPS) <= live
    assert all(reason for reason in DISCOVERY_GAPS.values())
    # An undiscoverable route remains covered by the universal gap join; it may
    # not be placed in this family's complete HTTP registry.
    from tests.census.adapters.d09_crud import family_operations
    assert set(DISCOVERY_GAPS).isdisjoint(operation.key for operation in family_operations())


@pytest.mark.allow_lock_inversion(reason="Fixture builders of many separate mounts share one rolled-back "
                                  "transaction, so locks of one mount's setup are still held during the next.")
def test_every_document_nested_and_polymorphic_mount_constructs_both_transport_inputs(worlds):
    from tests.census.adapters.d09_factory import missing_adapter_attempts
    from tests.census.completion_inventory_census_D09 import family_counts

    selected = tuple(operation for operation in operations() if family(operation) in {
        "json_documents", "nested_inputs", "polymorphic_inputs"})
    assert selected
    # This intentionally retains all unmet domain/protocol prerequisites by key.
    # Construction does not certify the hostile corpus or HTTP. Those retain
    # their independent guards and known strict product-defect parameters.
    # 1290 sweep: construct event worlds without a caller-held domain lock;
    # backend/apps/events/services_write_boundary.py:129, backend/apps/events/credentials/preparation.py:27
    missing, built = missing_adapter_attempts(selected, worlds.ordinary, domains=worlds, isolated_programme=True)
    counts = family_counts(selected, missing, built)
    if missing:
        details = "\n".join(f"{key}: {outcomes}" for key, outcomes in sorted(missing.items()))
        pytest.fail(f"{len(missing)} unconstructed mounts. Family counts {counts}\n{details}", pytrace=False)


def test_programme_join_returns_the_pending_card_for_the_selected_programme(worlds):
    from apps.id_programmes.models import IdProgrammeCard
    from tests.census.adapters.d09_factory import prepare_operation
    from tests.census.adapters.d09_mounts import mount_inputs
    from tests.census.inventory_census_D07 import answer

    operation, = [op for op in operations() if (op.name, op.method) == ("public-id-programme-join", "POST")]
    world = worlds.ordinary
    with mount_inputs(operation, world) as (bindings, values):
        request = prepare_operation(operation, world, bindings=bindings, values=values)
        assert request.serializer.is_valid(raise_exception=True)
        response = request.send()
    assert answer(response) == (201, None), response.data
    card = IdProgrammeCard.objects.get(programme__slug=bindings["programme_slug"],
                                      programme__organization__slug=bindings["slug"], user=world.actor,
                                      makerspace=world.space)
    assert card.status == IdProgrammeCard.Status.PENDING
    assert response.data == {"state": "waiting", "card_id": card.pk}


def test_large_finite_document_grammar_constructs_a_bounded_valid_witness():
    from tests.census.adapters.d09_documents import LIMIT
    schema = {"type": "object", "required": ["first", "second"], "properties": {
        "first": {"type": "integer", "enum": list(range(12))},
        "second": {"type": "integer", "enum": list(range(12))}}}
    # The 144 valid combinations exceed the budget; construction still returns
    # bounded witnesses that pass the complete declared grammar.
    values = candidates(schema)
    assert len(values) == LIMIT
    assert values == [{"first": index // 12, "second": index % 12} for index in range(LIMIT)]


def test_openapi_byte_witness_is_real_base64_and_not_an_attestation_proof():
    import base64
    values = candidates({"type": "string", "format": "byte"})
    assert values == ["eA=="]
    assert base64.b64decode(values[0], validate=True) == b"x"
