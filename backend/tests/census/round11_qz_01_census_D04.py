"""Round 11 lane qz (decision 759): warranty status days, computed on the tenant's own New York day.

``case.now`` is 23:30 on the scenario's local day, which is already the NEXT UTC day in every scenario, so a
product that took ``today`` from UTC would shift every threshold by one day. Expected values are literals
built from the scenario date, never from the product's own helper.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
SOON = 30


def offsets(case):
    """(days from the local day, expected status) at the unknown/expired/soon/active thresholds."""
    return ((None, "unknown"), (-1, "expired"), (0, "expiring_soon"), (SOON, "expiring_soon"),
            (SOON + 1, "active"))


def freeze_local_clock(case, patch):
    from datetime import datetime

    from apps.makerspaces import local_time as module

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return case.now.astimezone(tz)

    patch.setattr(module, "datetime", Clock)


def warranty_status(case, invoke, patch):
    for days, expected in offsets(case):
        expires = None if days is None else case.date + days * DAY
        assert invoke(NS(warranty_expires_on=expires), case.date) == expected, (days, case.name)
    # The UTC day is one day later than the local day here; that day must NOT be the threshold.
    assert invoke(NS(warranty_expires_on=case.date), case.date + DAY) == "expired"


def serializer_status(case, invoke, patch):
    from apps.warranty.serializers import WarrantySerializer

    freeze_local_clock(case, patch)
    serializer = WarrantySerializer(context={})
    for days, expected in offsets(case):
        expires = None if days is None else case.date + days * DAY
        host = NS(makerspace_id=7, makerspace=case.space(), warranty_expires_on=expires)
        assert invoke(serializer, host) == expected, (days, case.name)
    assert serializer.context["_space_local_today"] == {7: case.date}  # one lookup per space per response


def hosts(case):
    """One asset per expiry offset (plus one without a warranty row) in a persisted tenant."""
    from apps.inventory.models import InventoryAsset
    from apps.warranty.models import Warranty

    world = seed_world(case.now)
    rows = {}
    for days, _ in offsets(case):
        label = "none" if days is None else str(days)
        asset = InventoryAsset.objects.create(makerspace=world.space, product=world.objects["product"],
                                              asset_tag="W-" + label)
        Warranty.objects.create(makerspace=world.space, asset=asset, warranty_expires_on=(
            None if days is None else case.date + days * DAY))
        rows[days] = asset.pk
    rows["norow"] = InventoryAsset.objects.create(makerspace=world.space, product=world.objects["product"],
                                                  asset_tag="W-norow").pk
    return rows


def filter_status(case, invoke, patch):
    from apps.inventory.models import InventoryAsset

    rows = hosts(case)
    queryset = InventoryAsset.objects.filter(pk__in=rows.values())
    pick = lambda *offs: {rows[o] for o in offs}  # noqa: E731
    expected = {"unknown": pick(None, "norow"), "expired": pick(-1), "expiring_soon": pick(0, SOON),
                "active": pick(SOON + 1)}
    for status, pks in expected.items():
        assert set(invoke(queryset, status, case.date).values_list("pk", flat=True)) == pks, (status, case.name)
    assert invoke(queryset, "bogus", case.date).count() == len(rows)  # unknown status never narrows
    # One day later the same rows move: the local-day threshold is what decides, not the row's age.
    later = set(invoke(queryset, "expired", case.date + DAY).values_list("pk", flat=True))
    assert later == pick(-1, 0)


def apply_filters(case, invoke, patch):
    from apps.inventory.models import InventoryAsset

    rows = hosts(case)
    queryset = InventoryAsset.objects.filter(pk__in=rows.values())

    def got(filters, today=None):
        result = invoke(queryset, today or case.date, filters)
        return set(result.values_list("pk", flat=True))

    cutoff = case.date + SOON * DAY
    assert got({"expires_before": case.date - DAY}) == {rows[-1]}  # inclusive upper date
    assert got({"expires_before": case.date}) == {rows[-1], rows[0]}
    assert got({"expires_before": cutoff}) == {rows[-1], rows[0], rows[SOON]}
    assert got({"status": "expiring_soon", "expires_before": case.date}) == {rows[0]}
    assert got({"status": "active"}) == {rows[SOON + 1]}
    assert got({}) == set(rows.values())


_CASES = (("warranty.status", "warranty_status", warranty_status, False),
          ("warranty.serializers", "WarrantySerializer.get_status", serializer_status, False),
          ("warranty.views_report", "_filter_by_status", filter_status, True),
          ("warranty.views_report", "_apply_host_filters", apply_filters, True))


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness, _ in _CASES}
DATABASE_CASES = {key(module, name) for module, name, _, database in _CASES if database}
