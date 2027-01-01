"""The EXEC shard's mounts are proven from execution in both clients (decisions 944/954).

generated_service_census_D09's test proves EVERY declaration, so one other lane's red mount hides these results. This
runs the same executor over only the mounts of d09_effects_exec_NN shards and names each failure.
"""
import pytest

from tests.census.d09_effects_exec_01_census_D09 import MOUNTS
from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.generated_execution_census_D09 import execute
from tests.census.generated_service_effects_census_D09 import EFFECTS
from tests.census.input_inventory_census_D09 import operations

# Mounts whose owning helper graph reaches the notification fan-out (dispatch_channel / fanout), a recursive effectful
# chain that has no finite-invocation proof yet. Each stays a NAMED gap, never a pass: if a proof arrives the entry must
# be deleted (the exact-set assertion below fails on a stale entry), and any other unproven mount fails as before.
# The shared write-admission layers have grown since: the walk now reaches its 640 bound first and would need 2232
# (guardian terms) and 2379 (guest-pass revoke) visits, past the 768 ceiling, to name the same recursion again.
# Their effects, late failures and refusals are tested in tests/admin_api/test_unproven_mount_effects.py.
OPEN_RECURSION = {
    "POST /api/v1/admin/makerspaces/<int:makerspace_id>/guardian-terms "
    "[admin-guardian-terms; apps.admin_api.views_community_minors.GuardianTermsView]":
        (
            "apps.admin_api.views_community_minors.GuardianTermsView: owning helper graph exceeds 640 functions"),
    "POST /api/v1/admin/makerspaces/<int:makerspace_id>/guest-passes/<int:pass_id>/revoke "
    "[admin-guest-pass-revoke; apps.admin_api.views_guest_passes.GuestPassRevokeView]":
        (
            "apps.admin_api.views_guest_passes.GuestPassRevokeView: owning helper graph exceeds 640 functions"),
}
pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


def test_every_exec_shard_mount_is_proven_in_both_clients(record_property):
    live = {f"{op.view_key}|{op.method}": op for op in operations()}
    assert set(MOUNTS) <= set(EFFECTS) and set(MOUNTS) <= set(live), sorted(set(MOUNTS) - set(live))
    candidates = tuple(live[key] for key in MOUNTS)
    with seed_context(transactional=True):
        proven, gaps = execute(candidates, record_property)
    assert {op.key for op in candidates} - set(OPEN_RECURSION) == set(proven), gaps
    assert {key: gap.get("missing_fact", gap) for key, gap in gaps.items()} == OPEN_RECURSION
