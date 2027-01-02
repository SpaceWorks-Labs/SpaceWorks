"""Round 36, shard 02 (decisions 627, 760, 1016): Anthias player sync - the asset lifetime stamp and the retry backoff.

The world is a New York space with the ``display.anthias_push`` switch, a registered ``AnthiasPlayer`` and a paired ``DisplayScreen`` assigned to it (``tests/parity_0120/space_display`` builds the same
rows through HTTP). The player's API is an ``AnthiasClient`` TEST DOUBLE installed at the module's own import name (``apps.presence.anthias_sync.AnthiasClient``), recording ``create`` / ``update`` /
``delete``; the screen URL is the one stand-in (``display_url``, its secret decryption is not under test, ``asset_payload`` itself is proven by ``round11_r15b_02``).

* ``anthias_sync.sync_player``                  one clock read stamps both the asset ``start_date`` (the call instant, UTC wall text with the ``Z`` suffix) and ``last_synced_at``; the asset ends 3650 ELAPSED days later; a
  failed sync (``AnthiasError``) stamps nothing and records the reason
* ``tasks_anthias.sync_anthias_player_task``    on top of the real ``sync_player``: a RETRYABLE reason (timeout / unreachable / dns_failed / http_error) retries after ``min(900, 30 * 2 ** retries)`` ELAPSED
  seconds (30, 60, 120, 240, 480, 900, 900), any other reason or a success does not retry
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

TEXT = "%Y-%m-%dT%H:%M:%SZ"
PAIRED = datetime(2024, 1, 1, tzinfo=UTC)


def _world(slug):
    from apps.makerspaces.models import Makerspace, default_enabled_modules
    space = Makerspace.objects.create(name="Anthias", slug=slug, timezone="America/New_York",
                                      enabled_modules=sorted(set(default_enabled_modules()) | {"presence"}))
    space.enabled_features = sorted(set(space.enabled_features or []) | {"display.anthias_push"})
    space.save(update_fields=["enabled_features"])
    return space


def _player(space, *, screens=1):
    from apps.presence.models_anthias import AnthiasPlayer
    from apps.presence.models_display import DisplayScreen
    player = AnthiasPlayer.objects.create(makerspace=space, name="Lobby TV", host_url="http://192.168.1.20")
    for index in range(screens):
        screen = DisplayScreen.objects.create(makerspace=space, token_digest=uuid4().hex + uuid4().hex, code_expires_at=PAIRED,
                                              name=f"Screen {index}", panels=["here_now"], layout="playlist", slide_seconds={"here_now": 20}, claimed_at=PAIRED)
        screen.players.add(player)
    return player


def _double(patch, *, fail=None):
    """An ``AnthiasClient`` stand-in at the sync module's import name; ``fail`` is the reason ``detect`` raises."""
    from apps.presence import anthias_sync
    from apps.presence.anthias_client import AnthiasError
    log = NS(created=[], updated=[], deleted=[])

    class Client:
        def __init__(self, player):
            self.player = player

        def detect(self):
            if fail:
                raise AnthiasError(fail)
            return "v2", "0.19.1"

        def find(self, uri):
            return ""

        def create(self, payload):
            log.created.append(payload)
            return f"asset-{len(log.created)}"

        def update(self, asset_id, payload):
            log.updated.append((asset_id, payload))

        def delete(self, asset_id):
            log.deleted.append(asset_id)

    patch.setattr(anthias_sync, "AnthiasClient", Client)
    patch.setattr(anthias_sync, "display_url", lambda row: "https://spaces.example.test/display#k=secret")
    return log


def sync(invoke, case, patch):
    from apps.presence.models_anthias import AnthiasPlayer
    space = _world("r36-anthias-" + uuid4().hex[:8])
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        log = _double(patch)
        player = _player(space)
        invoke(player)
        stored = AnthiasPlayer.objects.get(pk=player.pk)
        assert (stored.status, stored.last_error, stored.last_synced_at) == ("ok", "", at), (case.name, at, stored.status, stored.last_synced_at)
        assert len(log.created) == 1, (case.name, at, log.created)
        payload = log.created[0]
        assert payload["start_date"] == at.strftime(TEXT), (case.name, at, payload["start_date"])
        assert payload["end_date"] == (at + timedelta(days=3650)).strftime(TEXT), (case.name, at, payload["end_date"])
        invoke(player)  # the second sync finds the link current: nothing is created again, whatever the clock
        assert len(log.created) == 1 and not log.updated, (case.name, at)
        failing = _player(space)
        _double(patch, fail="timeout")
        invoke(failing)
        refused = AnthiasPlayer.objects.get(pk=failing.pk)
        assert (refused.status, refused.last_error, refused.last_synced_at) == ("error", "timeout", None), (case.name, at, refused.status, refused.last_synced_at)


class _Retried(Exception):
    pass


def task(invoke, case, patch):
    from apps.presence import tasks_anthias
    space = _world("r36-anthias-task-" + uuid4().hex[:8])
    freeze(patch, case.bounds[1])
    celery_task = tasks_anthias.sync_anthias_player_task
    countdowns = []

    def retry(*args, countdown=None, **kwargs):
        countdowns.append(countdown)
        raise _Retried()
    patch.setattr(celery_task, "retry", retry)

    def run(player_id, retries):
        if retries == 0:
            return invoke(player_id)
        celery_task.push_request(retries=retries)  # Task.__call__ pushes a fresh request, so a later attempt runs the body directly
        try:
            return celery_task.run(player_id)
        finally:
            celery_task.pop_request()

    for reason in sorted(tasks_anthias.RETRYABLE):
        for retries, seconds in ((0, 30), (1, 60), (2, 120), (3, 240), (4, 480), (5, 900), (6, 900)):
            _double(patch, fail=reason)
            del countdowns[:]
            try:
                run(_player(space).pk, retries)
                raised = False
            except _Retried:
                raised = True
            assert raised and countdowns == [seconds], (case.name, reason, retries, countdowns)
    for reason in ("auth_failed", "not_found"):  # a permanent refusal is not retried
        _double(patch, fail=reason)
        del countdowns[:]
        run(_player(space).pk, 0)
        assert countdowns == [], (case.name, reason, countdowns)
    _double(patch)  # a healthy player is not retried either
    run(_player(space).pk, 0)
    assert countdowns == [], (case.name, "ok")


_K = (("presence.anthias_sync", "sync_player", sync), ("presence.tasks_anthias", "sync_anthias_player_task", task))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
DATABASE_CASES = set(CASES)
