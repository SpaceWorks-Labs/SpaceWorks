"""The generic structural-recursion proof holds on today's tree walkers and refuses every other recursion."""
import pytest

from apps.devices.adapters.schema import _errors
from apps.devices.services_adapter_config import _screen
from apps.forms_schema.conditions import validate_condition, visible
from tests.census.generated_recursion_census_D09 import finite_recursion
from tests.census.generated_structure_census_D09 import Refused, prove

pytestmark = pytest.mark.area_api_contract


@pytest.mark.parametrize("walker", (validate_condition, visible, _errors, _screen), ids=lambda item: item.__name__)
def test_the_logged_tree_walkers_are_pure_and_strictly_descend(walker):
    assert prove(walker) is None
    assert finite_recursion(walker) is True


def same_value(value):
    return same_value(value)


def descends_elsewhere(value, other):
    for item in value:
        descends_elsewhere(value, item)


def writes_while_descending(value):
    for item in value:
        value.save()
        writes_while_descending(item)


def rebinds_the_measure(value):
    value = value[0]
    return rebinds_the_measure(value[0])


def chained_receiver(value):
    for item in value:
        value.objects.filter(a=1)
        chained_receiver(item)


def takes_state_in(value):
    for item in value:
        extra = yield item
        yield from takes_state_in(extra)


def calls_unreviewed_helper(value):
    for item in value:
        print(item)
        calls_unreviewed_helper(item)


@pytest.mark.parametrize("walker,fact", (
    (same_value, "does not strictly shrink"), (descends_elsewhere, "does not strictly shrink"),
    (writes_while_descending, "persistence verb save"), (rebinds_the_measure, "rebound"),
    (chained_receiver, "receiver chain"), (takes_state_in, "generator state"),
    (calls_unreviewed_helper, "not a reviewed pure helper"),
), ids=lambda item: getattr(item, "__name__", item))
def test_any_other_recursion_is_refused_with_its_own_fact(walker, fact):
    with pytest.raises(Refused, match=fact):
        prove(walker)
    assert finite_recursion(walker) is False
