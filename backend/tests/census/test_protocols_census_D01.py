"""Decision 581 applicability and real non-DRF responses for every write mount."""
import pytest

from apps.audit.models import AuditLog
from tests.census.adapters.d01_classification import assert_no_input, classify
from tests.census.adapters.d01_nondrf import assert_behaviour
from tests.census.inventory_census_D01 import operations

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract]
NON_DRF = tuple(operation for operation in operations()
                if not hasattr(operation.callback, "cls"))


@pytest.mark.parametrize("operation", NON_DRF, ids=lambda operation: operation.key)
def test_every_non_drf_write_has_its_exact_public_http_behaviour(operation):
    assert classify(operation).kind == "non_drf"
    before = tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True))
    assert assert_behaviour(operation)
    assert tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True)) == before


def test_bodyless_classification_is_exhaustive_and_does_not_need_a_body_factory(record_property):
    counts = {"input": 0, "no_input": 0, "non_drf": 0}
    for operation in operations():
        contract = classify(operation)
        assert contract.kind in counts, operation.key
        counts[contract.kind] += 1
        if contract.kind == "no_input":
            assert_no_input(contract)
    assert sum(counts.values()) == len(operations())
    for name, count in counts.items():
        record_property("D01_classification_" + name, count)
