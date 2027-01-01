"""Order independence of the shared D02 family seeds behind the slot probe (decision 1081(5)).

`events-programme-*` and `admin-refund-case-*` slot cases build their HOME state from D02's per-family world rows. The same
case used to pass in one order and answer `stale_version` in another, because the module-scoped object world outlived each
case's rollback (see `census_object_world_case_isolation` in conftest.py). This module runs the SAME probe body, over the
same cases, in three different explicit orders (forward, reverse, a fixed shuffle). Every case must give the same verdict
in every order; with `inv_qualify*.flag` off only the pinned cases run, so pinning one of these families credits a case that
is proven stable under reordering.
"""
import random

import pytest

from tests.census.defects_census_D07 import object_marks
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import qualifying, select
from tests.census.inv_slots_D07 import eligible
from tests.census.test_inv_slots_D07 import ident, test_generated_slot_has_real_foreign_and_missing_probes as probe
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_slots]


@pytest.fixture(autouse=True)
def no_channel_usage_flush(monkeypatch):
    """The foreign/missing request counts a usage row for a makerspace id that does not exist; the per-process buffer may flush it inside the
    test transaction and the DEFERRED foreign key then fails at teardown (accounts/channel_usage.py `_buffer` -> `_upsert`). Telemetry is not
    under test: drop the buffered write (a product-side validation is reported separately)."""
    monkeypatch.setattr("apps.accounts.channel_usage._buffer", lambda *args, **kwargs: None)

FAMILIES = ("events-programme-", "admin-refund-case-")
# The cases that answered `stale_version` in decision 1081's runs (d07inv-8, d07inv-10), kept in every qualifying sample.
KNOWN = frozenset({"events-programme-member-application-detail", "events-programme-member-application-withdraw",
                   "events-programme-member-office-hours-booking-list", "events-programme-member-shift-signup-withdraw",
                   "events-programme-member-teams-submission-withdraw", "admin-refund-case-membership-suggestion"})
STRIDE = 5


def family():
    """Pinned family cases (regular suite); while qualifying, every STRIDE-th operation plus KNOWN (a full pass costs hours)."""
    found = [item for item in eligible() if item[0].bare_name.startswith(FAMILIES)]
    if qualifying(lane="f"):
        found = [item for index, item in enumerate(found) if index % STRIDE == 0 or item[0].bare_name in KNOWN]
    return [(item, transport) for item in select("slots", found, ident) for transport in ("browser", "native")]


def ordered(order):
    pairs = family()
    if order == "reverse":
        pairs.reverse()
    elif order == "shuffled":
        random.Random(1081).shuffle(pairs)
    return [pytest.param(item, transport, id=f"{transport}-{ident(item)}",
                         marks=[*object_marks(item[0], item[2]), getattr(pytest.mark, "inv_" + app_of(item[0]))])
            for item, transport in pairs]


def run(item, transport, object_world, settings):
    op, converter, selector, model, kind = item
    probe(op, converter, selector, model, kind, transport, object_world, settings)


@pytest.mark.parametrize("item,transport", ordered("forward"))
def test_family_order_forward(item, transport, object_world, settings):
    run(item, transport, object_world, settings)


@pytest.mark.parametrize("item,transport", ordered("reverse"))
def test_family_order_reverse(item, transport, object_world, settings):
    run(item, transport, object_world, settings)


@pytest.mark.parametrize("item,transport", ordered("shuffled"))
def test_family_order_shuffled(item, transport, object_world, settings):
    run(item, transport, object_world, settings)
