"""Resolver x decoder census; runtime construction is not HTTP persistence proof."""
import pytest

from tests.census.adapters import d09_probes as probes
from tests.census.adapters.d09_inputs import classified_inventory
from tests.census.adapters.d09_non_drf import non_drf_operations
from tests.census.defects_census_D09 import decoder_case
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.input_inventory_census_D09 import EXEMPTIONS, GAPS, operations, request_schemas

pytestmark = pytest.mark.area_api_contract
OPERATIONS = tuple({op.key: op for op in (*operations(), *non_drf_operations())}.values())


def decoder_inventory():
    fields, _bodyless, _protocols, missing = classified_inventory()
    return fields, missing


def schemas_for(operation):
    schemas, gap = request_schemas(operation)
    assert gap is None, (operation.key, GAPS[gap])
    assert schemas, operation.key
    return schemas


def test_every_exemption_has_a_checkable_written_reason():
    assert set(EXEMPTIONS) <= {operation.key for operation in OPERATIONS}
    assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
               for reason in EXEMPTIONS.values())
    assert OPERATIONS, "An empty resolver is not a passing census"
    assert len({operation.key for operation in OPERATIONS}) == len(OPERATIONS)


@pytest.mark.django_db(transaction=True)
def test_every_write_has_a_concrete_input_adapter(record_property):
    from tests.census.adapters.d09_factory import missing_adapter_attempts, seeded_world
    from tests.census.fixtures_census_D02 import seed_context
    from tests.census.completion_inventory_census_D09 import family_counts
    from tests.census.generated_inventory_census_D09 import ordered, report

    from tests.census.control_admin_family_census import credited_keys
    covered, bodyless, protocols, missing = classified_inventory()
    assert {op.key for group in (covered, bodyless, protocols) for op in group} | set(missing) == {op.key for op in OPERATIONS}
    # Decision 621: a /control/ mount whose admin form contract is generated has its input adapter.
    missing = {key: fact for key, fact in missing.items() if key not in credited_keys()}
    candidates = tuple(ordered(op for op in OPERATIONS if op.key in missing))
    report(record_property, "decoder", candidates, missing, set(), phase="before")
    with seed_context(transactional=True):
        world = seeded_world()
        unresolved, built = missing_adapter_attempts(
            candidates, world, probe=probes.prepared_corpus, isolated_programme=True)
    assert set(unresolved) | set(built) == set(missing)
    counts = family_counts([op for op in OPERATIONS if op.key in missing], unresolved, built)
    report(record_property, "decoder", candidates, unresolved, set(built), outcomes={**unresolved, **built})
    if unresolved:
        # 1290 sweep: keep the per-mount failure visible even when pytest truncates mapping diffs;
        # backend/apps/devices/views_adapter.py:63, backend/apps/integrations/notification_slack_views.py:129
        details = "\n".join(f"{key}: {outcomes}" for key, outcomes in sorted(unresolved.items()))
        pytest.fail(f"{len(unresolved)} missing input adapters. Family counts {counts}\n{details}", pytrace=False)


def test_device_adapter_event_one_of_matches_the_runtime_decoder():
    # 1290 sweep: check each envelope kind and the registered payload bounds; backend/apps/devices/openapi_adapter.py:82-90 and backend/apps/devices/services_adapter_status.py:105-110
    from tests.census.adapters.d09_device_events import assert_event_value_outcomes

    operation, = [op for op in OPERATIONS if (op.method, op.path) == ("POST", "/api/v1/device/adapter/v1/events")]
    assert_event_value_outcomes(operation)


@pytest.mark.parametrize("operation", tuple(decoder_case(op, "root") for op in decoder_inventory()[0]))
def test_every_object_decoder_refuses_every_nonobject_root_exactly(operation):
    probes.roots(operation, schemas_for(operation))


@pytest.mark.django_db
@pytest.mark.parametrize("operation", tuple(decoder_case(op, "types") for op in decoder_inventory()[0]))
def test_every_writable_field_has_exact_wrong_type_and_null_contracts(operation):
    probes.types(operation, schemas_for(operation))


@pytest.mark.django_db
@pytest.mark.parametrize("operation", tuple(decoder_case(op, "text") for op in decoder_inventory()[0]))
def test_text_corpus_and_opaque_json_have_exact_declared_field_outcomes(operation):
    probes.text(operation, schemas_for(operation))


@pytest.mark.parametrize("operation", decoder_inventory()[0], ids=lambda operation: operation.key)
def test_unknown_keys_are_refused_or_removed_before_services_receive_them(operation):
    probes.unknown(operation, schemas_for(operation))


@pytest.mark.parametrize("operation", decoder_inventory()[0], ids=lambda operation: operation.key)
def test_every_text_and_json_field_has_a_full_hostile_text_oracle(operation):
    probes.supported(operation, schemas_for(operation))
