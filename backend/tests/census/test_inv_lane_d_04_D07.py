"""D07-INV lane D committed-world probes (CEN-CD): the events admin routes that need tenant PII keys (inv_lane_d_05_D07).

Same two probe bodies as the rolled-back world, in lane B's COMMITTED encryption-on world (`committed_world`: the real encryption service
mints the keys; function-scoped, the database is flushed after each case, so this is its own module):

* `test_inv_slots_D07.test_generated_slot_has_real_foreign_and_missing_probes` for a slot whose model the code names;
* `test_inv_lane_d_03_D07.test_unknown_slot_value_is_refused_without_a_write` for a slot no model resolves.

Pins: `inv_lane_d_05_D07.record` (kind `lane_d_committed_slots`).
"""
import pytest

from tests.census import inv_lane_d_05_D07 as shard
from tests.census import test_inv_lane_d_03_D07 as unknown
from tests.census import test_inv_slots_D07 as slots
from tests.census.defects_census_D07 import object_marks
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import qualifying
from tests.census.test_inv_lane_b_02_D07 import committed_world  # noqa: F401  (fixture)

pytestmark = [pytest.mark.area_tenancy, pytest.mark.inv_lane_d_qualify]


def _chosen(idents, items):
    if qualifying(lane="d"):
        return items
    keep = shard.pinned_ids()
    return [item for item in items if idents(item) in keep]


def known_cases():
    items = [item for item in slots.eligible() if shard.committed(item[0])]
    return [pytest.param(*item, id=slots.ident(item), marks=[*object_marks(item[0], item[2]), getattr(pytest.mark, "inv_" + app_of(item[0]))])
            for item in _chosen(slots.ident, items)]


def unknown_cases():
    found = unknown.cases(include_committed=True)
    keep = None if qualifying(lane="d") else shard.pinned_ids()
    return [case for case in found if shard.committed(case.values[0]) and (keep is None or case.id in keep)]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,selector,model,kind", known_cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_d_committed_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, committed_world, settings):
    slots.test_generated_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, committed_world, settings)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,name", unknown_cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_d_committed_unknown_slot_value_is_refused(op, converter, name, transport, committed_world):
    unknown.test_unknown_slot_value_is_refused_without_a_write(op, converter, name, transport, committed_world)
