"""Lane E built-state slot probe (CEN-AE; D07 inventory obligation 1): the home request is built first by the real writers, the foreign
value is the same builders' row in the AWAY world (see `inv_lane_e_04_D07`). The assertions are lane C's `run_probe`, unchanged."""
import pytest

from tests.census import inv_lane_e_04_D07 as shard
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, pinned, qualifying
from tests.census.inv_probe_D07 import worlds
from tests.census.inv_slots_D07 import eligible
from tests.census.test_inv_lane_c_02_D07 import run_probe
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_e]


def ident(item):
    return case_id(item[0], item[2])


def cases():
    taken = pinned("slots")  # the shared probe already proved these
    chosen = [item for item in eligible() if app_of(item[0]) in shard.APPS and ident(item) not in taken]
    if not qualifying(lane="e"):
        keep = shard.pinned_ids()
        chosen = [item for item in chosen if ident(item) in keep]
    return [pytest.param(*item, id=ident(item), marks=[getattr(pytest.mark, "inv_" + app_of(item[0]))]) for item in chosen]


@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_e_built_state_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world,
                                                                     settings, monkeypatch, request):
    from tests.census.inv_lane_c_03_D07 import environment
    environment(op, settings, monkeypatch)
    from tests.census.inv_lane_a_07_D07 import environment as storage_double
    storage_double(op, monkeypatch)
    from tests.census.inv_lane_e_09_D07 import NATIVE_CUT_404, apply as lane_policy, native_cut_probe
    lane_policy(op, monkeypatch, request, transport)
    from tests.census import inv_lane_a_09_D07, inv_lane_a_11_D07, inv_lane_c_09_D07, inv_lane_e_08_D07
    pairs = {**inv_lane_e_08_D07.REVIEWED_PAIRS, **inv_lane_a_09_D07.REVIEWED_PAIRS}
    monkeypatch.setattr(inv_lane_c_09_D07, "SLOT_ORACLE_OVERRIDES",
                        {**inv_lane_c_09_D07.SLOT_ORACLE_OVERRIDES, **pairs, **inv_lane_a_11_D07.SLOT_ORACLE_OVERRIDES})
    # CEN-AE defect 2 (HiddenSpaceDisclosure xfail) removed: `tenant_migration/middleware.py::_concealed_from` answers an outsider 404.
    home, away = worlds(object_world)
    client = object_world.clients[transport]
    from tests.census.inv_lane_e_07_D07 import is_page_route
    page = is_page_route(op) and op.bare_name.startswith("organization-")
    if page:  # the organization editor is a platform-host surface (`organization_editor_origin_allowed`), as in the org-page census
        client.defaults["HTTP_HOST"] = "localhost"
    if transport == "native" and op.bare_name in NATIVE_CUT_404:
        native_cut_probe(op, converter, selector, model, kind, home, away, client)
        return
    try:
        run_probe(op, converter, selector, model, kind, transport, home, away, client)
    finally:
        if page:
            client.defaults.pop("HTTP_HOST", None)
    if (op.key, selector, transport) in pairs:  # a public foreign space is told; the same space made non-public must conceal (1081(2))
        inv_lane_e_08_D07.hidden_check(op, selector, transport, home, away, client)
