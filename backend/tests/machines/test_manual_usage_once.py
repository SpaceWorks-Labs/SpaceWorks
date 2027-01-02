"""money-once: typed machine usage books its material and price once per Idempotency-Key (no database)."""

from types import SimpleNamespace

import pytest

from apps.machines import service_manual_usage as usage
from apps.machines.models import Machine, MachineType, MachineUsageEntry
from tests.once_helpers import ACTOR, Log, Rows, books_once


def test_a_repeated_usage_is_booked_once(monkeypatch):
    machine = Machine(pk=5, makerspace_id=1, is_active=True)
    machine._state.fields_cache.update(makerspace=SimpleNamespace(pk=1), machine_type=MachineType(pk=2, capability_config={}))
    rows, locks = Rows(MachineUsageEntry), []
    chain = SimpleNamespace(get=lambda **_wanted: machine)
    monkeypatch.setattr(usage, "lock_makerspaces", lambda _ids, *, role, serialize: locks.append(serialize))
    monkeypatch.setattr(usage, "Machine", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda **_of: SimpleNamespace(select_related=lambda *args: chain))))
    monkeypatch.setattr(usage, "MachineUsageEntry", SimpleNamespace(objects=rows, Source=MachineUsageEntry.Source))
    monkeypatch.setattr(usage, "_usage_price", lambda *args, **kwargs: None)
    monkeypatch.setattr("apps.machines.usage_attribution.validate_attribution", lambda *args: None)
    monkeypatch.setattr(usage, "audit", Log(monkeypatch))

    def send(key, actor, minutes=30):
        return usage.log_typed_manual_usage.__wrapped__(
            machine, actor, duration_minutes=minutes, outcome="success", percent_complete=100, price="5", idempotency_key=key)
    books_once(send, lambda: len(rows.made), lambda key: send(key, ACTOR, 31))
    # A machine retired meanwhile still gives the first answer, and books nothing new.
    machine.is_active = False
    assert send("k1", ACTOR).repeat_of
    with pytest.raises(Exception, match="retired"):
        send("k3", ACTOR)
    assert len(rows.made) == 3 and set(locks) == {True}
