"""A dashboard view takes its space before the receipt; a paused host stays hidden from a joiner. No database."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import NotFound

from apps.analytics import services
from apps.id_programmes import join
from apps.space_controls.errors import SpaceSuspended


@pytest.mark.parametrize("space, locked", [(SimpleNamespace(pk=7), [((7,), "write")]), (None, [])])
def test_a_dashboard_view_locks_its_space_before_the_receipt(monkeypatch, space, locked):
    seen = []
    row = SimpleNamespace(provider="metabase", metabase_url="https://m.example", embed_secret="x",
                          dashboards=[{"id": 1}], get_embed_secret=lambda: "x")
    monkeypatch.setattr(services, "existing_row", lambda scope: row)
    monkeypatch.setattr(services, "uses_metabase", lambda provider: True)
    monkeypatch.setattr(services, "require_window_for_names", lambda *args: None)
    monkeypatch.setattr(services.embedding, "dashboard_url", lambda *args: ("https://m.example/e", None))
    monkeypatch.setattr(services, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(services, "lock_makerspaces", lambda ids, *, role: seen.append((ids, role)))
    monkeypatch.setattr(services, "record", lambda *args, **kwargs: seen.append("receipt"))
    services.embed(SimpleNamespace(makerspace=space, label="space"), None, 1)
    assert seen == [*locked, "receipt"]


def test_a_joiner_is_not_told_that_the_host_was_paused(monkeypatch):
    def paused(*args, **kwargs):
        raise SpaceSuspended()

    monkeypatch.setattr(join, "lock_makerspace", paused)
    user = SimpleNamespace(is_authenticated=True, is_active=True, access_status="active")
    with pytest.raises(NotFound):
        join.join.__wrapped__(user, SimpleNamespace(makerspace_id=1), answers={})
