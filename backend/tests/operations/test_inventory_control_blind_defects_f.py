"""Decision 596(4): report totals cannot disclose an open blind session's variance."""
import pytest

from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.reports_inventory_control import build_inventory_control
from tests.return_helpers import make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_stocktake]


def _session(space, product, status, blind, variance):
    session = StocktakeSession.objects.create(makerspace=space, status=status, blind=blind)
    StocktakeLine.objects.create(stocktake=session, product=product, expected_quantity=20,
                                 counted_quantity=20 + variance, variance_quantity=variance)
    return session


@pytest.mark.parametrize("status", [StocktakeSession.Status.DRAFT, StocktakeSession.Status.COUNTING])
@pytest.mark.parametrize("aggregate", [False, True])
def test_inventory_control_excludes_open_blind_variances_but_counts_the_sessions(status, aggregate):
    space = make_space("defects-f-blind")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"stocktake"})
    space.save(update_fields=["enabled_modules"])
    product = make_product(space)
    hidden = _session(space, product, status, True, -17)
    _session(space, product, status, False, -2)
    _session(space, product, StocktakeSession.Status.COMPLETED, True, 4)
    _session(space, product, StocktakeSession.Status.COMPLETED, False, -1)

    def totals():
        rows = build_inventory_control(None if aggregate else space.pk).records
        return {row["dimension"]: (row["count"], row["quantity"]) for row in rows
                if row["module_key"] == "stocktake" and row["metric_key"] == "session_status"
                and (not aggregate or row["makerspace_id"] == space.pk)}

    assert totals() == {status: (2, -2), "completed": (2, 3)}
    hidden.status = StocktakeSession.Status.COMPLETED
    hidden.save(update_fields=["status"])
    assert totals() == {status: (1, -2), "completed": (3, -14)}
    before = list(StocktakeLine.objects.filter(stocktake__makerspace=space).order_by("pk").values())
    space.enabled_modules.remove("stocktake")
    space.save(update_fields=["enabled_modules"])
    assert totals() == {}
    space.enabled_modules.append("stocktake")
    space.save(update_fields=["enabled_modules"])
    assert totals() == {status: (1, -2), "completed": (3, -14)}
    assert list(StocktakeLine.objects.filter(stocktake__makerspace=space).order_by("pk").values()) == before
