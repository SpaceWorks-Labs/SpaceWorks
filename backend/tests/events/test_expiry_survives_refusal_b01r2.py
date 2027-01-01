"""B01 r2 F10: an event-wide promotion refusal never undoes offer expiry (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace

from rest_framework.exceptions import ValidationError

from apps.events.hackathons import admission_maintenance as maintenance, admission_promotion


def test_the_sweep_returns_when_promotion_is_refused(monkeypatch):
    def refuse(ctx, **_more):
        raise ValidationError({"registration_audience": ["Enable this event audience feature first."]})

    monkeypatch.setattr(maintenance, "maintenance_boundary", lambda event_id: nullcontext(SimpleNamespace(event=SimpleNamespace(
        pk=1, status="published", ends_at=maintenance.timezone.now().replace(year=2999)))))
    monkeypatch.setattr(maintenance, "HackathonApplication", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(order_by=lambda *a: []))))
    monkeypatch.setattr(maintenance.transaction, "atomic", nullcontext)
    monkeypatch.setattr(admission_promotion, "promote_locked", refuse)
    assert maintenance.expire_due(event_id=1) == 0
