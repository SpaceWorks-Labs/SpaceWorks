"""The events scalar request-id reads of lane F (obligation 3): foreign and missing id of ONE query key after an admitted HOME control.

Each read names one object of a staff route; the probe builds the valid local request through the shared factory (with the lane's D02
facts), proves the HOME request is admitted with the key set to the home tenant's real object, then replaces only that key by a real
object of the OTHER tenant and by a missing id. Both answers must be identical (status, code and body: a foreign object must not read
as existing), nothing may be written and no seeded row may change. Passing cases are pinned under `lane_f_scalar` of
inv_pins_lane_f_D07.json by `python -m tests.census.inv_lane_f_01_D07 <-vv log>` and exported as SOURCE_INPUT_HTTP_CASES.
"""
import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.adapters.d07_models import local_row
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_f_01_D07 import SCALARS, pinned_scalars
from tests.census.inv_pins_D07 import qualifying
from tests.census.inv_probe_D07 import admitted, early, platform_only, refusal_pair, worlds
from tests.census.inventory_census_D07 import MISSING, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_events]


@pytest.fixture(autouse=True)
def no_channel_usage_flush(monkeypatch):
    """The foreign/missing request counts a usage row for a makerspace id that does not exist; the per-process buffer may flush it inside the
    test transaction and the DEFERRED foreign key then fails at teardown (accounts/channel_usage.py `_buffer` -> `_upsert`). Telemetry is not
    under test: drop the buffered write (a product-side validation is reported separately)."""
    monkeypatch.setattr("apps.accounts.channel_usage._buffer", lambda *args, **kwargs: None)


def operation_of(module, name):
    found = [op for op in operations() if op.method == "GET" and getattr(op, "cls", None) is not None
             and op.cls.__module__.endswith(module) and op.cls.__name__ == name]
    assert found, (module, name)
    return found[0]


def cases():
    keep = pinned_scalars()
    return [pytest.param(case, id=case) for case in SCALARS if qualifying(app="events") or case in keep]


def finalist_selection(world):
    """FinalistPreview (judging/views_l21b.py:31) reads a FINALIZED source round, an empty draft target round and the frozen snapshot to
    pick by hand. The judging family seed (D02 `d02_family_c2`) writes the finalized round and the eligible frozen submission through
    the real writers during `prepare`; the target round is saved by the real definition writer, exactly as D02's finalist map does."""
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_family_c2 import _selection, _target_round
    with boundary_tenant_write(world.space.pk):
        _target_round(world)
    return _selection(world)


def row_id(model, world):
    if model == "makerspaces.Makerspace":
        return world.space.pk
    from django.apps import apps
    return local_row(apps.get_model(model), world).pk


@pytest.mark.parametrize("case", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_scalar_request_id_read_has_foreign_and_missing_probes(case, transport, object_world):
    module, name, field, model = SCALARS[case]
    op = operation_of(module, name)
    home, away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    if field == "snapshot_ids":  # the id must name a snapshot of the home round's frozen projects (built by the judging seed)
        prepare(op, away, transport=transport)
        local, foreign = (finalist_selection(each)["snapshot_ids"][0] for each in (home, away))
        prepared.query = {**(prepared.query or {}), **finalist_selection(home)}
    else:
        local, foreign = row_id(model, home), row_id(model, away)
    assert foreign != local
    prepared.query = {**(prepared.query or {}), field: local}
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for each in (home, away) for row in each.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in (foreign, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, bindings=prepared.bindings,
                                  query={**prepared.query, field: target}))
        assert retained() == before
    assert all(response.status_code < 500 for response in responses), [answer(r) for r in responses]
    assert refusal_pair(responses), [(answer(r), r.data) for r in responses]
