"""FIX-955: the wall-clock logic in managed_hosting/online.py is either outside the D04 inventory or reviewed in it."""
from tests.census.inventory_census_D04 import census
from tests.census.registry_census_D04 import reviewed_operations

ONLINE = ("_marker_live", "_claim", "start_checkout")


def test_online_ttl_functions_are_not_silently_unreviewed():
    inventory = {operation.key for operation in census()[0]}
    reviewed = reviewed_operations()
    for name in ONLINE:
        key = f"apps/managed_hosting/online.py::{name}"
        assert key not in inventory or key in reviewed, f"{key} entered the D04 inventory without a reviewed row"


def test_online_uses_a_wall_clock_ttl_pinned_by_the_boundary_test():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[2] / "apps/managed_hosting/online.py").read_text(encoding="utf-8")
    assert "PENDING_TTL = 120" in source and "time.time() - float(handle[len(PENDING):]) < PENDING_TTL" in source
