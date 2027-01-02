"""The real adapter command functions over rows kept in memory: no database, the same lookups.

``Rows`` answers the few queryset calls those functions make. Every row is a real, unsaved model object.
"""
import uuid
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone

from apps.accounts.models import User
from apps.devices import services_adapter_commands as commands
from apps.devices import services_adapter_safety as safety
from apps.devices import services_adapter_webhook as webhook
from apps.devices import services_shelf_pointer as shelf
from apps.devices import stop_marks
from apps.devices import tagout_hold
from apps.devices.models import AdapterBinding, AdapterCommand, Device
from apps.machines.models import Machine
from apps.makerspaces.models import Makerspace

OPS = {
    "in": lambda value, wanted: value in wanted, "gt": lambda value, wanted: value is not None and value > wanted,
    "lte": lambda value, wanted: value is not None and value <= wanted,
    "gte": lambda value, wanted: value is not None and value >= wanted,
    "isnull": lambda value, wanted: (value is None) is wanted,
    "contains": lambda value, wanted: all(item in value for item in wanted),
}


def _matches(row, lookups):
    for lookup, wanted in lookups.items():
        parts, op = lookup.split("__"), lambda value, target: value == target
        if parts[-1] in OPS:
            op = OPS[parts.pop()]
        value = row
        for part in parts:
            value = value.get(part) if isinstance(value, dict) else getattr(value, part)
        if not op(value, wanted):
            return False
    return True


def _holds(row, query):
    """A ``Q`` object, so that the real query is what decides here too."""
    results = (_holds(row, child) if hasattr(child, "children") else _matches(row, dict([child])) for child in query.children)
    return (all if query.connector == "AND" else any)(results) != query.negated


class Rows:
    model = AdapterCommand

    def __init__(self, rows, store=None):
        self.rows, self.store = list(rows), store if store is not None else rows

    def _same(self, *_args, **_kwargs):
        return self

    select_for_update = select_related = all = _same

    def filter(self, *queries, **lookups):
        return Rows([row for row in self.rows if _matches(row, lookups) and all(_holds(row, q) for q in queries)],
                    self.store)

    def exclude(self, **lookups):
        return Rows([row for row in self.rows if not _matches(row, lookups)], self.store)

    def order_by(self, *names):
        rows = list(self.rows)
        for name in reversed(names):
            rows.sort(key=lambda row, key=name.lstrip("-"): getattr(row, key), reverse=name.startswith("-"))
        return Rows(rows, self.store)

    def values_list(self, *names, flat=False):
        if flat:
            return [getattr(row, names[0]) for row in self.rows]
        return [tuple(getattr(row, name) for name in names) for row in self.rows]

    def update(self, **values):
        for row in self.rows:
            for name, value in values.items():
                setattr(row, name, value)
        return len(self.rows)

    def first(self):
        return self.rows[0] if self.rows else None

    def get(self, **lookups):
        return self.filter(**lookups).rows[0]

    def exists(self):
        return bool(self.rows)

    def __iter__(self):
        return iter(self.rows)

    def create(self, **values):
        row = AdapterCommand(**values)
        self.store.append(row)
        return row


class Bridge:
    """One space, one adapter, one target; the clock moves only when a test moves it."""

    def __init__(self, monkeypatch, capabilities):
        self.now = timezone.now()
        self.commands, self.audits = [], []
        self.space = Makerspace(pk=1, name="Lab")
        self.device = Device(pk=uuid.uuid4(), makerspace=self.space, name="Bridge", status="active", key_version=1)
        self.binding = self.bind(capabilities)
        self.bindings = [self.binding]
        monkeypatch.setattr(AdapterCommand, "save", lambda row, **kwargs: None)
        monkeypatch.setattr(AdapterCommand, "objects", _Live(self.commands))
        monkeypatch.setattr(Device, "objects", Rows([self.device]))
        monkeypatch.setattr(AdapterBinding, "objects", _Live(self.bindings))
        clock = SimpleNamespace(now=lambda: self._tick())
        here = SimpleNamespace(atomic=nullcontext, on_commit=lambda run, robust=False: None)
        record = lambda actor, action, **kw: self.audits.append((action, kw.get("meta") or {}))  # noqa: E731
        for module in (commands, shelf):
            monkeypatch.setattr(module, "lock_tenant", lambda pk: self.space)
            monkeypatch.setattr(module, "timezone", clock)
            monkeypatch.setattr(module, "transaction", here)
        monkeypatch.setattr(commands, "scoped_binding", lambda actor, pk, child=None: self.binding)
        monkeypatch.setattr(commands, "authorize_staff", lambda *args, **kwargs: None)
        monkeypatch.setattr(commands, "adapter_device", lambda principal, lock=False: self.device)
        monkeypatch.setattr(commands, "locked_report_binding", lambda device, capability, **kwargs: self.binding)
        monkeypatch.setattr(commands, "audit_adapter", lambda space, device, action, meta=None: record(None, action, meta=meta))
        monkeypatch.setattr(commands, "_ack_receipt", self._ack_receipt)
        monkeypatch.setattr(commands.audit, "record", record)
        monkeypatch.setattr(webhook, "wake", lambda *args, **kwargs: None)
        # Tag-out is a database read of its own; ``test_tagout_starts_f8`` sets these to a tagged-out machine.
        monkeypatch.setattr(tagout_hold, "refuse_tagged_out", lambda machine_id: None)
        monkeypatch.setattr(tagout_hold, "open_since", lambda machine_id: None)
        monkeypatch.setattr(commands, "held_out", lambda machine_id: False)
        monkeypatch.setattr(stop_marks, "PrinterJob", SimpleNamespace(objects=_Live([])))

    def _ack_receipt(self, device, row):
        return next((meta for action, meta in self.audits if action == "devices.adapter_command_acked"
                     and meta["command_id"] == str(row.pk) and meta["outcome"] == row.status), None)

    def _tick(self):
        self.now += timedelta(milliseconds=1)
        return self.now

    def bind(self, capabilities):
        return AdapterBinding(pk=uuid.uuid4(), makerspace=self.space, device=self.device, enabled=True,
                              target_type="space", capabilities=list(capabilities), config={},
                              created_at=self.now - timedelta(days=1))

    def on_machine(self, pk, binding=None):
        """The machine is a loaded row too, so ``binding.machine`` asks no database."""
        (binding or self.binding).machine = Machine(pk=pk, makerspace=self.space, name="Laser")

    def later(self, seconds):
        self.now += timedelta(seconds=seconds)

    def send(self, capability, command, params=None, key=None):
        row = commands.enqueue(User(pk=5), self.binding.pk, capability, command, params or {}, idempotency_key=key)
        row.created_at = self.now
        return row

    def shelf(self, params):
        row = shelf._queue.__wrapped__(self.space, self.binding, params, None, "devices.adapter_shelf_shown", {})
        row.created_at = self.now
        return row

    def power_off(self, monkeypatch):
        monkeypatch.setattr(safety, "lock_tenant", lambda pk: self.space)
        monkeypatch.setattr(safety, "_already_off", lambda binding, now, since=None: False)
        assert safety.queue_power_off(self.binding, self._tick(), reason="idle") is True
        self.commands[-1].created_at = self.now
        return self.commands[-1]

    def lease(self):
        return commands.lease(SimpleNamespace(makerspace_id=1))["command"]

    def ack(self, leased, outcome="succeeded"):
        return commands.acknowledge(None, uuid.UUID(leased["command_id"]), {"lease_token": leased["lease_token"], "outcome": outcome})


class _Live(Rows):
    """The manager: every query starts from the rows as they are now."""

    def __init__(self, store):
        self.store = store

    @property
    def rows(self):
        return list(self.store)
