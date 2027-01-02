"""Unknown-value probe for the member-programme path slots whose model the code does not name (decision 1081(3)).

`inv_slots_D07.eligible()` only takes a slot whose model the code itself names (one ORM `pk=` lookup). The team, asset, signup and
stage-form slots of the member programme routes are resolved inside D02/D10 helpers, so no honest foreign object can be derived from
the view source. Each such slot is discharged here by an executed probe instead of an exemption: the valid LOCAL command (the shared
factory, D02 family seed, the lane's `d02_body_facts`) is admitted first, then ONE slot is replaced by a value that names nothing;
the answer must be a typed 4xx refusal (a status in 400-499 with a code), with no domain write and no change to any seeded row.
Pins: `python -m tests.census.inv_lane_f_01_D07 <-vv log>` (key `lane_f_slots`; the shard exports them as SLOT_PAIRS). Resume routes are
probed in the committed, encryption-on world of test_inv_lane_f_02_D07.
"""
from uuid import UUID

import pytest

from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_f_01_D07 import PRACTICE_CASE, RESUME, SLOT_KEY, mine, pinned_ids, pinned_scalars
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inv_probe_D07 import admitted, early, is_refusal, platform_only, worlds
from tests.census.inv_slots_D07 import base_covered, eligible
from tests.census.inventory_census_D07 import MISSING, PARAM, answer, operations, send
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_events]


@pytest.fixture(autouse=True)
def no_channel_usage_flush(monkeypatch):
    """The foreign/missing request counts a usage row for a makerspace id that does not exist; the per-process buffer may flush it inside the
    test transaction and the DEFERRED foreign key then fails at teardown (accounts/channel_usage.py `_buffer` -> `_upsert`). Telemetry is not
    under test: drop the buffered write (a product-side validation is reported separately)."""
    monkeypatch.setattr("apps.accounts.channel_usage._buffer", lambda *args, **kwargs: None)


def unnamed():
    """(op, converter, selector) of every slot of the lane's routes that neither a guard nor the slot probe can name a model for."""
    named = {(item[0].key, item[2]) for item in eligible()} | base_covered()
    return [(op, converter, name) for op in operations() if mine(op) and not any(part in op.path for part in RESUME)
            for converter, name in PARAM.findall(op.path)
            if name not in {"makerspace_id", "makerspace_pk"} and (op.key, name) not in named]


def ident(item):
    return case_id(item[0], item[2])


def cases():
    items = unnamed()
    if not qualifying(app="events"):
        keep = pinned_ids(SLOT_KEY)
        items = [item for item in items if ident(item) in keep]
    return [pytest.param(*item, id=ident(item)) for item in items]


@pytest.mark.parametrize("op,converter,selector", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unknown_value_in_unnamed_slot_is_refused_without_writes(op, converter, selector, transport, object_world):
    home, _away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    assert selector in prepared.bindings, (op.key, selector, prepared.bindings)
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)
    unknown = UUID(int=MISSING) if converter == "uuid" else MISSING

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for row in home.objects.values()], domain_audit_count())

    before = retained()
    with no_domain_writes(route_name=op.bare_name):
        response = send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: unknown})
    assert retained() == before
    assert is_refusal(response) and answer(response)[1], (op.key, selector, answer(response), response.data)


@pytest.mark.parametrize("case", [pytest.param(PRACTICE_CASE, id=PRACTICE_CASE)
                                  if qualifying(app="events") or PRACTICE_CASE in pinned_scalars() else pytest.param(None, marks=pytest.mark.skip)])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "PRODUCT DEFECT (CEN-BF): apps/events/mentoring/views_completion.py:40-45 passes any well-formed practice_run_id to "
    "import_export.export_teams, which answers 200 with an empty export and writes an export audit row; an id that names no practice run "
    "must be a typed 404 with no write. Fix: resolve the practice run in the event first (404 not_found)."))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unknown_practice_run_id_is_refused_without_writes(case, transport, object_world):
    """`practice_run_id` (apps/events/mentoring/views_completion.py:39) is a team-mapping UUID with no model of its own, so there is no
    foreign object (decision 1098): the valid export is admitted first, then the key is replaced by a UUID that names no practice run;
    the answer must be a typed 4xx refusal, with no write and no change to any seeded row."""
    from tests.census.inv_lane_f_01_D07 import SCALARS  # noqa: F401  (the table of the sibling probe)
    op = next(op for op in operations() if op.method == "GET" and getattr(op, "cls", None) is not None
              and op.cls.__module__.endswith("mentoring.views_completion") and op.cls.__name__ == "TeamExportView")
    home, _away = worlds(object_world)
    client = object_world.clients[transport]
    prepared = prepare(op, home, transport=transport)
    prepared.query = {**(prepared.query or {}), "format": "csv"}
    if not platform_only(op) and not early(op):
        admitted(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for row in home.objects.values()], domain_audit_count())

    before = retained()
    with no_domain_writes(route_name=op.bare_name):
        response = send(client, op, body=prepared.body, bindings=prepared.bindings,
                        query={**prepared.query, "practice_run_id": str(UUID(int=MISSING))})
    assert retained() == before
    assert is_refusal(response) and answer(response)[1], (answer(response), getattr(response, "data", None))
