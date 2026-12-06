"""D07-INV lane D qualifier: runs EVERY eligible slot / tenantless case of this lane's apps without the shared qualify flag.

The shared `inv_qualify*.flag` makes every probe module of every lane parametrize all cases while it holds `on`; with
a queue of lanes that is a hazard. This module re-uses the generated probe bodies (`test_inv_slots_D07`,
`test_inv_tenantless_D07`) unchanged and parametrizes only the lane's own apps, with the SAME case ids. Its log is turned into
pins by the record script (see the report); the regular pinned suite then re-proves each pin in the shared modules.
"""
from functools import lru_cache

import pytest

from tests.census import test_inv_slots_D07 as slots
from tests.census import test_inv_tenantless_D07 as tenantless
from tests.census.defects_census_D07 import object_marks
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_d_qualify]

MINE = frozenset({"events", "machines", "backup", "tenant_migration", "presence", "analytics", "managed_hosting"})


@lru_cache(maxsize=1)
def platform_names():
    """Superadmin-only operations: proved by `test_inv_platform_D07` (platform actor) and `test_inv_lane_d_05_D07`; the manager-driven
    probes here would be refused at the HOME control (403), which is the platform authority, not a concealment gap (decision 1085(3))."""
    from tests.census.test_inv_platform_D07 import eligible
    return frozenset(op.bare_name for op in eligible())


def mine(op):
    """The lane's apps; events only its admin route family (the member and public ones belong to lanes B and F)."""
    from tests.census.inv_lane_d_05_D07 import committed  # encryption-on routes: test_inv_lane_d_04_D07 (their own world)
    return (app_of(op) in MINE and (app_of(op) != "events" or "/admin/" in op.path) and not committed(op)
            and op.bare_name not in platform_names())


def slot_cases():
    return [pytest.param(*item, id=slots.ident(item), marks=[*object_marks(item[0], item[2]),
                                                                getattr(pytest.mark, "inv_" + app_of(item[0]))])
            for item in slots.eligible() if mine(item[0])]


def tenantless_cases():
    return [pytest.param(op, id=case_id(op), marks=getattr(pytest.mark, "inv_" + app_of(op)))
            for op in tenantless.eligible() if mine(op)]


@pytest.mark.parametrize("op,converter,selector,model,kind", slot_cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_d_slot_case(op, converter, selector, model, kind, transport, object_world):
    slots.test_generated_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world)


@pytest.mark.parametrize("op", tenantless_cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_d_tenantless_case(op, transport, object_world):
    tenantless.test_tenantless_staff_route_conceals_a_foreign_and_missing_tenant_hint(op, transport, object_world)
