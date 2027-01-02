"""B01 r4 F2: applications without hackathons are swept, and missed offers are renewed (no database)."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

from django.utils import timezone

from apps.events import tasks_programme
from apps.integrations import operation_failure_policy
from apps.events.hackathons import admission_maintenance as maintenance, admission_rsvp, admission_transactions
from apps.events.hackathons.admission_models import HackathonConfig
from apps.makerspaces import scheduled_scope


def test_an_applications_only_space_is_swept(monkeypatch):
    config = SimpleNamespace(event_id=7, event=SimpleNamespace(makerspace=None, makerspace_id=5))
    done = []
    monkeypatch.setattr(operation_failure_policy, "safely", lambda **kw: None)
    monkeypatch.setattr(tasks_programme, "runtime_active", lambda app: True)
    monkeypatch.setattr(tasks_programme, "servable_queryset", lambda rows, **kw: rows)
    monkeypatch.setattr(tasks_programme.bounded, "page", lambda rows, label, **_more: rows)
    monkeypatch.setattr(scheduled_scope, "live_space_ids",
                        lambda source, *_rest: {5} if "events.applications" in source.split("|") else set())
    monkeypatch.setattr(HackathonConfig, "objects", SimpleNamespace(filter=lambda **kw: SimpleNamespace(
        select_related=lambda *a: SimpleNamespace(
            order_by=lambda *b: [config] if kw["event__makerspace_id__in"] else []))))
    monkeypatch.setattr(admission_transactions, "feature_enabled", lambda space, key: key == "events.applications")
    for name in ("freeze_closed_applications", "renew_missed_offers", "expire_due", "resume_waitlist"):
        monkeypatch.setattr(maintenance, name, lambda name=name, **kw: done.append(name), raising=False)
    assert tasks_programme.sweep_admission_deadlines_task.run() == 1  # past the recovery gate, which reads the database
    assert done == ["freeze_closed_applications", "renew_missed_offers", "expire_due", "resume_waitlist"]


def test_a_missed_offer_gets_a_fresh_period_and_a_notice(monkeypatch):
    now = timezone.now()
    offer = SimpleNamespace(pk=4, state="offered", rsvp_due_at=now - timedelta(days=9), version=2, save=lambda: None)
    told, asked = [], {}
    event = SimpleNamespace(status="published", starts_at=now + timedelta(days=9), ends_at=now + timedelta(days=30))

    def rows(**kw):
        asked.update(kw)
        return SimpleNamespace(order_by=lambda *a: [offer])

    monkeypatch.setattr(maintenance, "maintenance_boundary", lambda event_id: nullcontext(SimpleNamespace(event=event)))
    monkeypatch.setattr(maintenance, "HackathonApplication", SimpleNamespace(objects=SimpleNamespace(
        filter=rows, select_for_update=lambda: SimpleNamespace(get=lambda **kw: offer))))
    monkeypatch.setattr(admission_rsvp, "subject_applications_locked", lambda app: (None, []))
    monkeypatch.setattr(maintenance, "record", lambda *a, **kw: None)
    monkeypatch.setattr(maintenance, "notice", lambda ctx, app, kind: told.append(kind))
    monkeypatch.setattr(maintenance, "_renewed_before", lambda ctx, app: False, raising=False)
    monkeypatch.setattr(maintenance, "_return_frozen_time", lambda ctx: None)
    assert maintenance.renew_missed_offers(event_id=1) == 1
    assert offer.rsvp_due_at > now + timedelta(hours=47) and told == ["rsvp_extended"]
    assert asked["rsvp_due_at__lte"] < now - timedelta(minutes=55)
