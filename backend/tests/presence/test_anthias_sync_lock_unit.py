"""The space is never held while a display player is called, and a result that could not be saved is not sent twice."""
import logging
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import pytest

from apps.presence import anthias_sync
from apps.presence.anthias_client import AnthiasClient, AnthiasError

URL = "https://spaces.example.test/display#k=secret"


class Rows(list):
    def select_related(self, *_a, **_k):
        return self

    order_by = exclude = filter = select_related

    def first(self):
        return self[0] if self else None


class Link:
    objects = Rows()
    saved = []

    def __init__(self, player, display, asset_id):
        self.player, self.display, self.asset_id = player, display, asset_id
        self.synced_hash = self.uri_hash = ""

    def save(self):
        Link.saved.append(self)


@pytest.fixture
def world(monkeypatch):
    state = SimpleNamespace(gate=0, locked=False, closed=False, calls=[], assets={}, keeps=False)
    space = SimpleNamespace(pk=4)
    screen = SimpleNamespace(pk=7, name="Lobby", layout="clock")
    player = SimpleNamespace(pk=9, makerspace=space, makerspace_id=4, host_url="http://192.168.1.20", username="",
                             api_version="", get_password=lambda: "", screens=Rows([screen]), links=Rows(),
                             save=lambda **_k: None)

    @contextmanager
    def tenant_write(_pk):
        if state.closed:
            raise RuntimeError("space is being moved")
        state.gate += 1
        try:
            yield
        finally:
            state.gate, state.locked = state.gate - 1, False

    def lock(*_a, **_k):
        state.locked = True

    def request(self, method, path, json=None):
        state.calls.append((method, state.gate, state.locked))
        if method == "POST":
            state.assets["a1"] = {**json, "asset_id": "a1"}
            state.on_create()
            return {"asset_id": "a1"}
        if method == "DELETE":
            if state.keeps:
                raise AnthiasError("http_error", 500)
            state.assets.pop(path.rsplit("/", 1)[1])
            return {}
        return list(state.assets.values()) if path.endswith("/assets") else {}

    state.on_create = lambda: None
    monkeypatch.setattr(anthias_sync, "tenant_write", tenant_write)
    monkeypatch.setattr(anthias_sync, "lock_makerspaces", lock)
    monkeypatch.setattr(anthias_sync.transaction, "atomic", nullcontext)
    monkeypatch.setattr(anthias_sync, "anthias_enabled", lambda _space: True)
    monkeypatch.setattr(anthias_sync, "_claim_player_sync", lambda _player, **_more: True)
    monkeypatch.setattr(anthias_sync, "display_url", lambda _row: URL)
    monkeypatch.setattr(anthias_sync, "AnthiasAssetLink", Link)
    monkeypatch.setattr(anthias_sync.AnthiasPlayer, "objects", Rows([player]))
    monkeypatch.setattr(anthias_sync.audit, "record", lambda *_a, **_k: None)
    monkeypatch.setattr(AnthiasClient, "_request", request)
    Link.saved = []
    state.player = player
    return state


def test_no_player_call_runs_inside_the_space_lock_or_its_write_gate(world):
    world.player.screens.append(SimpleNamespace(pk=8, name="Door", layout="clock"))
    anthias_sync.sync_player(world.player)
    assert [method for method, _gate, _locked in world.calls].count("POST") >= 1
    assert all(gate == 0 and not locked for _method, gate, locked in world.calls)
    assert len(Link.saved) == 2 and world.player.last_error == ""


@pytest.mark.parametrize("keeps", [False, True], ids=["taken back", "player refuses"])
def test_a_refused_save_takes_the_new_asset_back_and_the_next_sync_adds_no_copy(world, caplog, keeps):
    world.keeps = keeps
    world.on_create = lambda: setattr(world, "closed", True)
    with caplog.at_level(logging.WARNING), pytest.raises(RuntimeError):
        anthias_sync.sync_player(world.player)
    record = next(row for row in caplog.records if row.getMessage() == "anthias_sync_not_recorded")
    assert record.changed_asset_ids == ["a1"] and Link.saved == []
    assert list(world.assets) == (["a1"] if keeps else [])
    assert [(gate, locked) for method, gate, locked in world.calls if method == "DELETE"] == [(0, False)]

    world.closed, world.on_create = False, lambda: None
    anthias_sync.sync_player(world.player)
    assert [method for method, *_ in world.calls].count("POST") == (1 if keeps else 2)  # what stayed is taken over
    assert list(world.assets) == ["a1"]
    assert [link.asset_id for link in Link.saved] == ["a1"]


def test_a_closed_space_is_refused_before_the_first_call(world):
    world.closed = True
    with pytest.raises(RuntimeError):
        anthias_sync.sync_player(world.player)
    assert world.calls == []
