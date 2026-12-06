"""Generated complete HTTP families plus narrow independent depth regressions."""
import pytest
from rest_framework.parsers import JSONParser

from tests.census.adapters.d09_crud import family_operations
from tests.census.adapters.d09_depth import decoder_accepts
from tests.census.adapters.d09_factory import seeded_world
from tests.census.adapters.d09_inputs import classified_inventory
from tests.census.adapters.d09_non_drf import non_drf_operations
from tests.census.adapters.d09_worlds import DomainWorlds
from tests.census.corpus_census_D09 import DEEP_ARRAY_JSON, DEEP_JSON
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.generated_execution_census_D09 import source_inventory
from tests.census.generated_http_census_D09 import UnboundedJSONDefect, prove
from tests.census.input_inventory_census_D09 import operations

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]
_fields, _bodyless, _protocols, _gaps = classified_inventory()
_excluded = {op.key for op in (*_bodyless, *_protocols, *family_operations())}
CANDIDATES = tuple(op for op in {op.key: op for op in (*operations(), *non_drf_operations())}.values()
                   if op.key not in _excluded)
PLANS, SOURCE_GAPS = source_inventory(CANDIDATES)


def entries():
    for operation, plan in PLANS.values():
        inherited = any(issubclass(parser, JSONParser) and parser.parse is JSONParser.parse
                        for parser in operation.callback.cls.parser_classes)
        marks = [pytest.mark.xfail(strict=True, raises=UnboundedJSONDefect,
            reason="CENSUS-D09-1: default JSONParser depth exhaustion; unrelated assertions stay red")] if (
                inherited and (not decoder_accepts(DEEP_JSON) or not decoder_accepts(DEEP_ARRAY_JSON))) else []
        yield pytest.param((operation, plan), marks=marks, id=operation.key)


@pytest.mark.parametrize("entry", tuple(entries()))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_generated_mount_executes_its_entire_declared_corpus_and_persisted_read(entry, transport):
    operation, plan = entry
    with seed_context(transactional=True):
        world = DomainWorlds(seeded_world()).for_operation(operation)
        prove(operation, plan, world, transport)


def test_every_remaining_mounted_write_has_a_plan_or_its_exact_missing_fact():
    assert CANDIDATES
    assert set(PLANS).isdisjoint(SOURCE_GAPS)
    assert set(PLANS) | set(SOURCE_GAPS) == {op.key for op in CANDIDATES}
    assert all(gap["owner"] and gap["missing_fact"].strip() for gap in SOURCE_GAPS.values())
    assert {key: gap for key, gap in SOURCE_GAPS.items() if "discovery_error" in gap} == {}
    # This inventory is NOT complete-HTTP registration. Only executed two-client
    # outcomes can reduce the universal guard's missing list.
    from tests.census.test_http_census_D09 import COMPLETE_HTTP_KEYS
    assert set(PLANS).isdisjoint(COMPLETE_HTTP_KEYS)
