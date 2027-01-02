"""The receipt of a finished bulk run or test mail is never lost because the space closed meanwhile. No database."""
from contextlib import nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core import closing_receipt as module
from apps.integrations import space_smtp_gate
from apps.integrations.mail_providers import probe_space
from apps.makerspaces import member_register_bulk, membership_admission_bulk
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable

SPACE, NOW = NS(pk=7), datetime(2026, 12, 26, tzinfo=UTC)
CLOSED = [NotFound(), SpaceSuspended(), SpaceReadOnly()]
FROZEN = [SourceMigrationGateClosed("copying"), SourceMigrationGateUnavailable("unknown")]


@pytest.fixture
def world(monkeypatch):
    state = NS(refusal=None, row=NS(pk=7), rows=[], marks=[])

    def lock(ids, *, role, no_key):
        assert (tuple(ids), no_key) == ((7,), True)
        if role == "write" and state.refusal:
            raise state.refusal
        return NS(get=lambda: state.row, first=lambda: state.row)

    monkeypatch.setattr(module, "lock_makerspace_rows", lock)
    monkeypatch.setattr(module.transaction, "atomic", nullcontext)
    monkeypatch.setattr(audit, "record", lambda actor, action, **kw: state.rows.append((action, kw)))
    monkeypatch.setattr(space_smtp_gate, "mark_verified", lambda space, now: state.marks.append(now))
    return state


def write_each():
    results = [{"id": 1, "ok": True, "code": ""}, {"id": 2, "ok": False, "code": "refused"}]
    member_register_bulk._record_summary(None, SPACE, "send_reminder", results)
    membership_admission_bulk._record_summary(None, SPACE, "approve", results)
    return probe_space._record_probe(None, SPACE, True, "provider_accepted", NOW)


@pytest.mark.parametrize("refusal", [None, *CLOSED], ids=["open", "archived", "paused", "read_only"])
def test_an_open_or_closed_space_keeps_its_own_receipt(world, refusal):
    world.refusal = refusal
    verified_at = write_each()
    assert [(action, kw["makerspace"], kw["target"]) for action, kw in world.rows] == [
        (action, world.row, SPACE)
        for action in ("membership.register_bulk_applied", "membership.bulk_decided", "email.smtp_probe_ran")]
    assert world.rows[0][1]["meta"] == {"bulk_action": "send_reminder", "rows": 2, "applied": 1, "refused": 1}
    assert world.rows[1][1]["meta"] == {"decision": "approve", "request_ids": [1], "refused": 1}
    # A mail account is a setting: a closed space's setting stays as it is, and the answer says so.
    assert (verified_at, world.marks) == ((NOW, [NOW]) if refusal is None else (None, []))


@pytest.mark.parametrize("refusal", FROZEN, ids=["copying", "unknown"])
def test_during_a_copy_the_platform_log_keeps_the_receipt(world, refusal):
    world.refusal = refusal
    assert write_each() is None and world.marks == []
    assert [(kw["makerspace"], kw["target"]) for _action, kw in world.rows] == [(None, SPACE)] * 3


def test_a_space_that_is_gone_leaves_the_receipt_in_the_platform_log(world):
    world.refusal, world.row = NotFound(), None
    write_each()
    assert [kw["makerspace"] for _action, kw in world.rows] == [None] * 3
