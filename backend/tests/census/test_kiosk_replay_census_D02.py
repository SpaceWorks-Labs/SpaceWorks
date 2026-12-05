"""Round 7: Station kiosk replay prepare/execute keyed by client_command_id.

replay_prepare/replay_execute keep one ReplayCommand per (station stream,
client_command_id) holding the canonical fingerprint (replay_fingerprint.py);
an identical prepare returns the same replay, an identical execute returns the
stored result, and a changed envelope under the same id is 409 idempotency_conflict.
Real station session + operator lease (tests/hardware_requests/replay_helpers.py);
only object storage presigning is isolated there.
"""
from copy import deepcopy

import pytest

from apps.audit.models import AuditLog
from apps.boxes.models import BoxScan
from apps.hardware_requests.models import ReplayCommand
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.hardware_requests.replay_helpers import envelope, execute, prepare, replay_env  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_guest_handover, pytest.mark.area_request_workflow,
              pytest.mark.area_audit]
CASES = {
    "apps.hardware_requests.replay_views.KioskReplayPrepareView:POST": ("assign_box",),
    "apps.hardware_requests.replay_views.KioskReplayExecuteView:POST": ("assign_box",),
}


def _changed(data):
    changed = deepcopy(data)
    changed["payload"]["box_code"] = "another-box"
    return changed


def test_prepare_retry_returns_the_same_replay_without_writing(replay_env):
    env, data = replay_env, envelope(replay_env)
    first = prepare(env, data)
    assert first.status_code == 200, first.data
    row = ReplayCommand.objects.get()
    assert (str(row.client_command_id), row.state, str(first.data["replay_id"])) == (
        data["client_command_id"], "prepared", str(row.pk))
    before = effects()
    replay = prepare(env, data)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


def test_prepare_changed_envelope_under_the_same_command_is_a_typed_conflict(replay_env):
    env, data = replay_env, envelope(replay_env)
    assert prepare(env, data).status_code == 200
    before = effects()
    refused = prepare(env, _changed(data))
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)


def test_execute_retry_returns_the_stored_result_with_one_box_scan(replay_env):
    env, data = replay_env, envelope(replay_env)
    assert prepare(env, data).status_code == 200
    first = execute(env, data)
    assert first.status_code == 200, first.data
    assert first.data["result_request_id"] == env.request.pk
    assert BoxScan.objects.filter(request=env.request).count() == 1
    assert AuditLog.objects.filter(action="kiosk.replay_succeeded").count() == 1
    before = effects()
    replay = execute(env, data)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)


def test_execute_changed_envelope_under_the_same_command_is_a_typed_conflict(replay_env):
    env, data = replay_env, envelope(replay_env)
    assert prepare(env, data).status_code == 200
    assert execute(env, data).status_code == 200
    before = effects()
    refused = execute(env, _changed(data))
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "idempotency_conflict")
        unchanged(before)
