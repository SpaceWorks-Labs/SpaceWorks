"""D07 inventory lane A: an unknown vocabulary word / token / public slug is refused (decision 1081, item 3).

A valid LOCAL command is built by the shared factory and the unmodified HOME request must be admitted; then exactly one slot
is replaced by a value that names nothing. The answer must be a typed 4xx (never a 2xx, never a 5xx), no domain write may
happen and no seeded row may change. Only pinned cases run unless a lane flag is `on` (see inv_pins_D07.qualifying)."""
import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_a_03_D07 import ident, pinned, vocab_slots
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import qualifying
from tests.census.inv_probe_D07 import admitted, early, platform_only, worlds
from tests.census.inventory_census_D07 import answer, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a_vocab]
UNKNOWN = "d07-unknown-value"


def typed(response):
    """A typed refusal: an error `code`, or a field-keyed error naming the slot (`{"decision": [ErrorDetail(code=invalid)]}`)."""
    data = getattr(response, "data", None)
    if isinstance(data, dict) and isinstance(data.get("code"), str) and data["code"]:
        return True
    def coded(value):
        items = value if isinstance(value, (list, tuple)) else [value]
        return bool(items) and all(getattr(item, "code", None) for item in items)
    return isinstance(data, dict) and bool(data) and all(coded(value) for value in data.values())


def vocab_bindings(op):
    """A REAL vocabulary word for a slot the factory cannot derive: the first registered security-setting key."""
    if op.bare_name == "admin-makerspace-security-lock":
        from apps.makerspaces.security_settings_registry import REGISTRY
        return {"key": REGISTRY[0].key}
    return None


def cases():
    keep = None if qualifying(lane="a") else pinned()
    return [pytest.param(*item, id=ident(item), marks=getattr(pytest.mark, "inv_" + app_of(item[0])))
            for item in vocab_slots() if keep is None or ident(item) in keep]


@pytest.mark.parametrize("op,converter,selector", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unknown_slot_value_is_refused_without_writes(op, converter, selector, transport, object_world):
    home, _away = worlds(object_world)
    client = object_world.clients[transport]
    from tests.census.adapters.d07_inline_superadmin import is_inline_superadmin
    prepared = prepare(op, home, transport=transport, bindings=vocab_bindings(op))
    assert selector in prepared.bindings, (op.key, selector, prepared.bindings)
    if not platform_only(op) and not early(op) and not is_inline_superadmin(op):  # inline superadmin: a Space Manager is never admitted
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get() for row in home.objects.values()],
                domain_audit_count())

    before = retained()
    with no_domain_writes(route_name=op.bare_name):
        response = send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: UNKNOWN})
    assert retained() == before
    status, code = answer(response)
    assert 400 <= status < 500 and typed(response), (op.key, selector, transport, status, getattr(response, "data", None))
