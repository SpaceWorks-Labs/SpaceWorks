"""Explicit support/producer debt; strict xfails never expand with the live graph."""
import ast
from pathlib import Path

import pytest

from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_policy_support import descriptors
from tests.census.test_notifications_census_D15_source import inventory, manifest, reachable, SINKS

pytestmark = pytest.mark.area_notifications
HERE = Path(__file__).parent


def rows(name):
    result = []
    for path in sorted(HERE.glob("test_notifications_census_D15_joins_*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                result.extend(ast.literal_eval(node.value))
    return result


SUPPORT_GAPS = frozenset(rows("SUPPORT_GAPS"))
PRODUCERS = dict(rows("PRODUCERS"))
PRODUCER_GAPS = frozenset(key for key, value in PRODUCERS.items() if not value)
EVENTS = [(str(feature), event) for feature, events in FEATURE_EVENTS.items() for event in events]


@pytest.mark.parametrize("feature,event", [pytest.param(*row, marks=pytest.mark.xfail(strict=True,
    reason="CENSUS-D15-1: legacy event has no reviewed source/audience/channel/timing descriptor"))
    if row in SUPPORT_GAPS else row for row in EVENTS])
def test_every_event_has_reviewed_source_support(feature, event):
    assert descriptors(feature, event), (feature, event)


def test_support_gap_rows_are_exact_and_stale_rows_fail():
    actual = {row for row in EVENTS if not descriptors(*row)}
    assert actual == SUPPORT_GAPS, {"new": actual - SUPPORT_GAPS, "stale": SUPPORT_GAPS - actual}


@pytest.mark.parametrize("pair", [pytest.param(row, marks=pytest.mark.xfail(strict=True,
    reason="CENSUS-D15-2: no reviewed producer join; dynamic event expansion needs an explicit contract"))
    if row in PRODUCER_GAPS else row for row in sorted(PRODUCERS)])
def test_each_event_has_a_reviewed_producer_reaching_the_transport_seam(pair):
    data = inventory()
    by_identity = {entry[0]: name for name, entry in data["functions"].items()}
    assert PRODUCERS[pair], pair
    for identity in PRODUCERS[pair]:
        assert identity in by_identity, (pair, identity)
        assert reachable(data, by_identity[identity], SINKS), (pair, identity)


def test_producer_join_rows_cannot_silently_disappear_or_gain_unregistered_keys():
    from tests.census.test_notifications_census_D15_registry import live_events
    assert set(PRODUCERS) == live_events()


# These shared owning services serve web/native and station replay. Import is a
# separate no-replay disposition: historical materialization must not call them.
ENTRYPOINTS = {
    "apps.hardware_requests.direct_loan_workflow.issue_direct_loan":
        "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_issue_return_and_replay_have_one_confirmation_per_outcome",
    "apps.hardware_requests.direct_loan_returns.return_direct_loan":
        "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_issue_return_and_replay_have_one_confirmation_per_outcome",
    "apps.hardware_requests.self_checkout_issue.checkout_tool":
        "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_issue_return_and_replay_have_one_confirmation_per_outcome",
    "apps.hardware_requests.self_checkout_returns.return_tool":
        "tests/hardware_requests/test_issue_return_notification_surface_parity.py::test_issue_return_and_replay_have_one_confirmation_per_outcome",
}


@pytest.mark.parametrize("entrypoint,citation", ENTRYPOINTS.items())
def test_declared_loan_entrypoints_reach_the_shared_producer_and_keep_effect_proof(entrypoint, citation):
    from tests.census.cited_proofs_cx9_recon import assert_cited
    data = inventory()
    assert entrypoint in data["functions"]
    assert reachable(data, entrypoint, {"apps.hardware_requests.notification_loan_lifecycle.notify"})
    assert_cited(citation, '"direct", "public"', '"web", "native"', "intents.count() == before")


def test_every_transition_writer_has_a_notify_audit_only_internal_or_pinned_disposition():
    """CENSUS-D15-3 closed: the reviewed loan rows plus family dispositions (test_notifications_census_D15_dispositions)."""
    data = inventory()
    from tests.census import engine_dispositions_census_D15 as engine
    from tests.census.test_notifications_census_D15_dispositions import TABLES
    from tests.census.test_notifications_census_D15_transitions import TRANSITIONS, validate_dispositions
    validate_dispositions(data["writers"], TRANSITIONS)
    result = engine.classify(TABLES)
    missing = {ident for ident in data["writers"] if result[ident][0] == "unclassified"}
    assert not missing, {"unclassified_writers": sorted(missing)}


def test_platform_operator_can_edit_summary_contacts_in_the_existing_editor():
    editor = HERE.parents[2] / "frontend/src/features/staff/OperationalNoticeSettings.tsx"
    assert "space_summaries" in editor.read_text(encoding="utf-8")
