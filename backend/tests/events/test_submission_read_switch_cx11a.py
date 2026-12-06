"""524: hackathon-only submission reads hide while applications remain enabled."""
import pytest

from tests.events.test_nested_switch_commands_cx11a import outsiders, request
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("name", ["submissions", "submission-detail"])
@pytest.mark.parametrize("key", ["events.hackathons", "events"])
def test_submission_read_guard_precedes_preparation_and_restores_same_snapshot(native, name, key):
    space, client, foreign, rows = world(native)
    assert "events.applications" in space.enabled_features
    kwargs = {"pk": rows["event"].pk}
    if name.endswith("detail"):
        kwargs["submission_id"] = rows["submission"].pk
    before = domain_snapshot()
    for enabled in (True, False, True):
        if not enabled:
            field, original = disable(space, key)
        elif "original" in locals():
            restore(space, field, original)
        # 506 pairs real browser missing/foreign event IDs; 494 keeps native binding. 506/625 (1224): an event-ID
        # route's browser outsider gets the uniform surface_policy 403, byte-identical for a missing event.
        outsiders(foreign, native, name, kwargs, {}, "get", browser=(403, "permission_denied"))
        with no_domain_writes():
            response = request(client, name, kwargs, method="get")
        if enabled:
            assert response_pair(response) == (200, None)
            actual = response.data["results"] if name == "submissions" else [response.data]
            assert [(row["id"], row["snapshot_id"], row["team_id"], row["version"]) for row in actual] == [
                (rows["submission"].pk, rows["snapshot"].pk, rows["team"].pk, rows["submission"].version)]
            if name == "submissions":
                assert response.data["count"] == 1
        else:
            assert response_pair(response) == (404, "module_disabled" if key == "events" else "not_found")
            assert "events.applications" in space.enabled_features
        assert domain_snapshot() == before
