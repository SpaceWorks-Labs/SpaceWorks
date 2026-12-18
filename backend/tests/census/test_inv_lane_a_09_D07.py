"""Measured open counts of the D07 inventory guard (CEN-AE). Prints (run with `-s`) the same sets the guard subtracts, in total and for
the lane A/E apps; it asserts nothing about them (the guard owns the verdicts) so the numbers can be read from any run's log."""
from collections import Counter

import pytest

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_a]


def test_print_open_counts_of_the_inventory_guard():
    from tests.census.inv_open_sets_D07 import (app_of, open_operations, open_path_slots, open_related_declarations,
                                                open_scalar_reads, open_serializer_relations, open_tenantless_staff)
    from tests.census.inv_lane_a_06_D07 import APPS as apps_a
    from tests.census.inv_lane_e_04_D07 import APPS as apps_e
    mine = set(apps_a) | set(apps_e)
    slots, ops, tenantless = open_path_slots(), open_operations(), open_tenantless_staff()
    relations, errors = open_serializer_relations()
    print("\nD07_OPEN total slots=%d ops=%d tenantless=%d related=%d scalar=%d serializer=%d errors=%d" % (
        len(slots), len(ops), len(tenantless), len(open_related_declarations()), len(open_scalar_reads()), len(relations), len(errors)))
    for label, rows in (("slots", [item[0] for item in slots]), ("ops", ops), ("tenantless", tenantless)):
        by_app = Counter(app_of(op) for op in rows)
        print("D07_OPEN %s mine=%d by_app=%s" % (label, sum(v for k, v in by_app.items() if k in mine), dict(sorted(by_app.items()))))
