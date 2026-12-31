"""What the Station's offline queue retries: 423 with these codes. A moved space is concealed (404) instead."""

import pytest
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.models import SourceMigrationGate
from tests.hardware_requests.replay_helpers import envelope, prepare, replay_env  # noqa: F401
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor

pytestmark = pytest.mark.django_db


def read_only(space):
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})


def paused(space):
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)


def frozen(space):
    close_gate(space, make_actor())


def moved_away(space):
    close_gate(space, make_actor(), state=SourceMigrationGate.State.MIGRATED_OUT)
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())


@pytest.mark.parametrize("close,expected", [
    (read_only, (423, "space_read_only")), (paused, (423, "space_suspended")),
    (frozen, (423, "tenant_migration_quiesced")), (moved_away, (404, "not_found")),
])
def test_prepare_answers_a_closed_space(replay_env, close, expected):  # noqa: F811
    data = envelope(replay_env)
    close(replay_env.space)
    response = prepare(replay_env, data)
    assert (response.status_code, response.json()["code"]) == expected


@pytest.mark.parametrize("close", [paused, frozen])
def test_without_a_live_operator_a_closed_space_stays_concealed(replay_env, monkeypatch, close):  # noqa: F811
    data = envelope(replay_env)
    close(replay_env.space)
    monkeypatch.delitem(replay_env.headers, "HTTP_X_KIOSK_OPERATOR_LEASE")
    response = prepare(replay_env, data)
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
