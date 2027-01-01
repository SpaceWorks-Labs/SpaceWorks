"""B01 r7: a space being moved is skipped without an alert, and a cancelled move gives offers their time back
(no database)."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import tasks_programme
from apps.events.hackathons import admission_maintenance as maintenance, admission_rsvp, admission_transactions
from apps.events.hackathons.admission_models import HackathonConfig
from apps.integrations import operation_failure_policy
from apps.makerspaces import scheduled_scope
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


def test_a_moving_space_is_skipped_with_one_line_and_no_alert(monkeypatch):
    config = SimpleNamespace(event_id=7, event=SimpleNamespace(makerspace=None, makerspace_id=5))
    sent, lines, ran = [], [], []
    monkeypatch.setattr(operation_failure_policy, "safely", lambda **kw: sent.append(kw))
    monkeypatch.setattr(tasks_programme, "runtime_active", lambda app: True)
    monkeypatch.setattr(tasks_programme, "servable_queryset", lambda rows, **kw: rows)
    monkeypatch.setattr(tasks_programme.bounded, "page", lambda rows, label, **_more: rows)
    monkeypatch.setattr(tasks_programme, "logger", SimpleNamespace(
        info=lambda message, **kw: lines.append("info"), exception=lambda message, **kw: lines.append("error")))
    monkeypatch.setattr(scheduled_scope, "live_space_ids", lambda source, *_rest: {5})
    monkeypatch.setattr(HackathonConfig, "objects", SimpleNamespace(filter=lambda **kw: SimpleNamespace(
        select_related=lambda *a: SimpleNamespace(order_by=lambda *b: [config]))))
    monkeypatch.setattr(admission_transactions, "feature_enabled", lambda space, key: True)

    def closed(**kw):
        ran.append(kw)
        raise SourceMigrationGateClosed("moving")

    for name in ("freeze_closed_applications", "renew_missed_offers", "expire_due", "resume_waitlist"):
        monkeypatch.setattr(maintenance, name, closed)
    assert tasks_programme.sweep_admission_deadlines_task.run() == 0
    assert len(ran) == 1 and sent == [] and lines == ["info"]


@pytest.mark.parametrize(("purpose", "given", "extended"), [
    ("migration", False, True), ("migration", True, False), ("backup", False, False),
])
def test_a_cancelled_move_gives_the_frozen_time_back_once(monkeypatch, purpose, given, extended):
    now = timezone.now()
    closed, reopened, due = now - timedelta(hours=30), now - timedelta(minutes=5), now - timedelta(hours=20)
    offer = SimpleNamespace(pk=4, state="offered", rsvp_due_at=due, version=2, save=lambda: None,
                            _meta=SimpleNamespace(label_lower="events.hackathonapplication"))
    told = []

    def audit_rows(**kw):
        if kw["action"] == "event.hackathon.rsvp_extended":
            return SimpleNamespace(exists=lambda: given)
        return SimpleNamespace(order_by=lambda *a: SimpleNamespace(
            values_list=lambda *b: SimpleNamespace(first=lambda: (closed, {"purpose": purpose}))))

    monkeypatch.setattr(maintenance, "SourceMigrationGate", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(values_list=lambda *a, **k: SimpleNamespace(first=lambda: reopened)))))
    monkeypatch.setattr(maintenance, "AuditLog", SimpleNamespace(objects=SimpleNamespace(filter=audit_rows)))
    monkeypatch.setattr(maintenance, "HackathonApplication", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(order_by=lambda *a: [offer]),
        select_for_update=lambda: SimpleNamespace(get=lambda **kw: offer))))
    monkeypatch.setattr(admission_rsvp, "subject_applications_locked", lambda app: (None, []))
    monkeypatch.setattr(maintenance, "record", lambda ctx, action, item, **kw: told.append(kw["reason_code"]))
    monkeypatch.setattr(maintenance, "notice", lambda ctx, item, kind: told.append(kind))
    event = SimpleNamespace(makerspace=None, starts_at=now + timedelta(days=5))
    maintenance._return_frozen_time(SimpleNamespace(event=event))
    assert offer.rsvp_due_at == (due + (reopened - closed) if extended else due)
    assert told == (["move_cancelled", "rsvp_extended"] if extended else [])
