"""State writers behind a guard, each run from every value its row can be in.

Database free: the rows live in a small stand-in that applies the writer's own filter.
"""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from apps.operations.models_reminders import ReminderSchedule

STEPS = tuple(ReminderSchedule.State.values)


class Row(NS):
    def save(self, update_fields):
        self.saved = tuple(update_fields)


class Rows:
    """The few queryset calls these writers make, over rows in memory."""

    def __init__(self, rows, store=None):
        self.rows, self.store = list(rows), rows if store is None else store

    def filter(self, **wanted):
        def match(row, key, value):
            name, _, test = key.partition("__")
            found = getattr(row, name)
            return found is not None and found <= value if test == "lte" else found == value

        kept = [row for row in self.rows if all(match(row, key, value) for key, value in wanted.items())]
        return Rows(kept, self.store)

    def select_for_update(self, **kwargs):
        return self

    def first(self):
        return self.rows[0] if self.rows else None

    def exists(self):
        return bool(self.rows)

    def update(self, **values):
        for row in self.rows:
            vars(row).update(values)
        return len(self.rows)

    def create(self, **values):
        row = Row(pk=len(self.store) + 1, **values)
        self.store.append(row)
        return row


def _spare():
    return NS(version=3, broker=NS(backend="local"), wrapped=NS(wrapped_dek=b"w", broker_key_id="k", dek=b"d"))


@pytest.mark.parametrize("latest", [0, 2, 3, 4])
def test_a_restore_stores_its_spare_key_only_above_every_earlier_version(monkeypatch, latest):
    from apps.backup import space_restore_sealing as sealing
    from apps.encryption.crypto import PiiKeyUnavailable

    keys = []
    monkeypatch.setattr(sealing, "lock_makerspace", lambda *a, **k: NS(pk=1))
    monkeypatch.setattr(sealing.services, "_latest_version", lambda _space: latest)
    monkeypatch.setattr(sealing.services, "_audit", lambda *a, **_more: None)
    monkeypatch.setattr(sealing, "MakerspaceEncryptionKey", NS(objects=Rows(keys)))
    if latest >= 3:
        with pytest.raises(PiiKeyUnavailable):
            sealing._save(1, _spare())
        assert keys == []
    else:
        assert sealing._save(1, _spare()).key is keys[0] and keys[0].version == 3


def _key_world(monkeypatch, rows):
    from apps.encryption import services

    model = services.MakerspaceEncryptionKey

    class Keys(Rows):
        def get(self, **wanted):
            found = self.filter(**wanted).first()
            if found is None:
                raise model.DoesNotExist
            return found

    monkeypatch.setattr(services, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(services, "lock_makerspace", lambda *a, **k: NS(id=1, pk=1))
    monkeypatch.setattr(services, "dek_cache", NS(set=lambda *a: None, invalidate=lambda *a: None))
    monkeypatch.setattr(services, "key_for", lambda row: "key")
    monkeypatch.setattr(services, "_audit", lambda *a, **_more: None)
    monkeypatch.setattr(services, "unwrap_dek", lambda row: b"old")
    monkeypatch.setattr(services, "MakerspaceEncryptionKey",
                        NS(Status=model.Status, DoesNotExist=model.DoesNotExist, objects=Keys(rows)))
    return services, model


@pytest.mark.parametrize("seen,latest,active", [(0, 0, False), (2, 2, False), (2, 3, False), (2, 2, True)])
def test_a_first_key_is_created_only_when_none_is_active_and_no_version_moved(monkeypatch, seen, latest, active):
    keys = [Row(pk=1, version=seen, status="active")] if active else []
    services, _model = _key_world(monkeypatch, keys)
    versions = iter([seen, latest])
    monkeypatch.setattr(services, "_latest_version", lambda _space: next(versions))
    monkeypatch.setattr(services, "next_version", lambda _space, last: last + 1)
    broker = NS(backend="local", create_dek=lambda *a: NS(wrapped_dek=b"w", broker_key_id="k", dek=b"new"))
    before = len(keys)
    made = services._provision_dek(1, broker, Rows(keys).filter(status="active"))
    if active:
        assert made.dek == b"old" and len(keys) == before
    elif seen != latest:
        assert made is None and keys == []
    else:
        assert made.dek == b"new" and [key.version for key in keys] == [seen + 1]


@pytest.mark.parametrize("status", ["active", "rotated", "disabled"])
@pytest.mark.parametrize("version", [1, 2])
def test_a_rotation_turns_over_only_the_active_key_it_has_seen(monkeypatch, status, version):
    from apps.encryption.crypto import PiiKeyUnavailable

    old = Row(pk=1, version=version, status=status, rotated_at=None, makerspace=None)
    keys = [old]
    services, model = _key_world(monkeypatch, keys)
    space = NS(id=1, pk=1)
    monkeypatch.setattr(services, "lock_makerspace", lambda *a, **k: space)
    old.makerspace = space
    wrapped = NS(wrapped_dek=b"w", broker_key_id="k", dek=b"new")
    publish = lambda: services._publish_rotation(1, 1, 3, NS(backend="local"), wrapped)
    if status == "active" and version == 1:
        assert publish().key is keys[1]
        assert (old.status, old.rotated_at is not None, keys[1].version) == ("rotated", True, 3)
    else:
        with pytest.raises(PiiKeyUnavailable if status == "active" else model.DoesNotExist):
            publish()
        assert keys == [old] and (old.status, old.rotated_at) == (status, None)


@pytest.mark.parametrize("earlier", [None, "queued", "leased", "succeeded", "failed", "expired"])
@pytest.mark.parametrize("retry,can_fetch", [(True, True), (True, False), (False, True), (False, False)])
def test_a_tag_out_stop_is_queued_once_and_only_for_a_reachable_adapter(monkeypatch, earlier, retry, can_fetch):
    from apps.devices import tagout_hold

    now = timezone.now()
    binding = NS(pk=4, device=NS(pk=9, key_version=1), device_id=9)
    order = (binding, "control", "power", {"on": False})
    commands = [] if earlier is None else [Row(pk=1, binding=binding, capability="control", command="power",
                                               params={"on": False}, status=earlier, created_at=now)]

    class Commands(Rows):
        def filter(self, **wanted):
            since = wanted.pop("created_at__gte", None)
            found = super().filter(**wanted)
            return Rows([row for row in found.rows if row.created_at >= since], self.store)

    monkeypatch.setattr(tagout_hold, "AdapterCommand", NS(objects=Commands(commands)))
    monkeypatch.setattr(tagout_hold, "reachable", lambda *a: can_fetch)
    monkeypatch.setattr(tagout_hold, "audit", NS(record=lambda *a, **k: None))
    monkeypatch.setattr(tagout_hold, "transaction", NS(on_commit=lambda *a, **k: None))
    before = len(commands)
    on_its_way = tagout_hold._queue_stop(NS(makerspace=NS(pk=1)), None, now,
                                         now - timedelta(minutes=1) if retry else None, *order)
    already = retry and earlier is not None  # any stop made since the tag-out is not repeated
    assert on_its_way is (already or can_fetch)
    assert len(commands) - before == (0 if already or not can_fetch else 1)


@pytest.mark.parametrize("status", ["pending", "sending", "sent", "failed", "skipped"])
@pytest.mark.parametrize("stale", [True, False])
def test_only_a_broken_off_sending_invite_is_marked_failed(monkeypatch, status, stale):
    from apps.id_programmes import invites

    saved = []
    log = NS(status=status, error="", lease_token="old", source_metadata={}, save=lambda **k: saved.append(k))
    monkeypatch.setattr("apps.integrations.services.sending_claim_is_stale", lambda row: stale)
    invites._settle_broken_off(log)
    settles = status == "sending" and stale
    assert (log.status, bool(saved), log.lease_token != "old") == ("failed" if settles else status, settles, settles)


@pytest.mark.parametrize("status", ["pending", "sending", "sent", "failed", "skipped"])
@pytest.mark.parametrize("age,error", [(timedelta(days=30), ""), (timedelta(days=30), "deferred: quota"),
                                       (timedelta(), "")])
def test_only_a_waiting_row_nobody_holds_back_is_closed(monkeypatch, status, age, error):
    from apps.integrations import stale_pending

    saved = []
    row = NS(status=status, error=error, lease_token="old", updated_at=timezone.now() - age,
             save=lambda **k: saved.append(k))
    monkeypatch.setattr(stale_pending, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(stale_pending, "_locked", stale_pending._locked.__wrapped__)
    monkeypatch.setattr(stale_pending, "lock_audited_rows", lambda rows, **k: NS(first=lambda: row))

    class Log:
        pk = 1
        objects = NS(filter=lambda **k: None)

    closes = status == "pending" and bool(age) and not error
    assert stale_pending.close(Log()) is closes
    assert (row.status, bool(saved)) == ("failed" if closes else status, closes)


def _step(monkeypatch, state, **facts):
    from apps.operations import reminder_handover, reminder_services

    row = Row(pk=1, source="src", state=state, claim_token=None, claimed_at=None, attempts=0,
              remind_at=timezone.now() - timedelta(minutes=1), makerspace=facts.get("space"))
    vars(row).update({key: value for key, value in facts.items() if key != "space"})
    space, steps = NS(pk=1), Rows([row])
    row.makerspace = space
    for module in (reminder_handover, reminder_services):
        monkeypatch.setattr(module, "_reminders", lambda _space: steps)
        monkeypatch.setattr(module, "_reminder_write", lambda _pk: nullcontext())
    monkeypatch.setattr(reminder_handover, "lock_makerspaces", lambda *a, **k: None)
    completed = []
    monkeypatch.setattr(reminder_handover, "complete_reminder", lambda **k: completed.append(k))
    for name in ("_incident", "close_if_settled"):
        monkeypatch.setattr(reminder_handover, name, lambda *a, **k: None)
    return reminder_handover, space, row, completed


@pytest.mark.parametrize("state", STEPS)
def test_a_step_is_claimed_for_the_handover_only_while_it_is_pending(monkeypatch, state):
    handover, space, row, completed = _step(monkeypatch, state)
    monkeypatch.setattr(handover, "deliver", lambda *a, **k: "dispatched")
    outcome = handover.hand_over(space, NS(normalize_claim=None), 1, timezone.now(), None,
                                 current=None, enabled=None)
    claimed = state == ReminderSchedule.State.PENDING
    assert (outcome, len(completed)) == (("dispatched", 1) if claimed else (None, 0))
    assert (row.state, row.claim_token is not None) == (("claimed", True) if claimed else (state, False))


@pytest.mark.parametrize("state", STEPS)
@pytest.mark.parametrize("held", [None, "mine", "another"])
@pytest.mark.parametrize("attempts", [0, 8])
def test_a_failure_keeps_due_only_a_pending_step_or_the_workers_own_claim(monkeypatch, state, held, attempts):
    handover, space, row, completed = _step(monkeypatch, state, attempts=attempts,
                                            claim_token="theirs" if held == "another" else "token")
    now = timezone.now()
    handover.keep_due(space, NS(key="src"), 1, now, claim_token=None if held is None else "token")
    own = state == ReminderSchedule.State.CLAIMED and held == "mine"
    if state == ReminderSchedule.State.PENDING or own:
        gave_up = attempts + 1 >= handover.MAX_ATTEMPTS
        assert (row.attempts, row.remind_at > now, len(completed)) == (attempts + 1, True, int(gave_up))
        assert row.state == ("claimed" if gave_up else "pending")
    else:
        assert (row.state, row.attempts, completed) == (state, attempts, [])


@pytest.mark.parametrize("state", STEPS)
@pytest.mark.parametrize("over", [True, False])
def test_only_a_claim_whose_lease_ended_is_taken_over(monkeypatch, state, over):
    handover, space, row, _completed = _step(monkeypatch, state, claim_token="token")
    now = timezone.now()
    row.claimed_at = now - handover.LEASE + timedelta(0 if over else 1)
    handover.take_over(space, NS(key="src"), now)
    taken = state == ReminderSchedule.State.CLAIMED and over
    assert (row.state, row.claim_token) == (("pending", None) if taken else (state, "token"))


@pytest.mark.parametrize("state", STEPS)
@pytest.mark.parametrize("mine", [True, False])
def test_a_claim_is_given_back_only_by_its_holder(monkeypatch, state, mine):
    _handover, space, row, _completed = _step(monkeypatch, state, claim_token="token")
    from apps.operations.reminder_services import release_claim

    retry_at = timezone.now() + timedelta(hours=1)
    release_claim(makerspace=space, reminder=NS(pk=1, claim_token="token" if mine else "other"), retry_at=retry_at)
    back = state == ReminderSchedule.State.CLAIMED and mine
    assert (row.state, row.claim_token, row.remind_at == retry_at) == (
        ("pending", None, True) if back else (state, "token", False))
