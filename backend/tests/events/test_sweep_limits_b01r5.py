"""B01 r5 F1-F3: a place taken again starts clean; renewal is once and bounded; old events close quietly
(no database)."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import attendance_confirmation as attendance, tasks_programme
from apps.events.hackathons import admission_maintenance as maintenance, admission_promotion, admission_rsvp
from apps.integrations import operation_failure_policy


def test_the_old_reply_is_removed_and_kept_in_the_audit(monkeypatch):
    removed, logged = [], []
    rows = SimpleNamespace(values=lambda *a: SimpleNamespace(first=lambda: {"answer": "no", "effect": "released"}),
                           delete=lambda: removed.append(True))
    monkeypatch.setattr(attendance, "EventAttendanceReply", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: rows)))
    monkeypatch.setattr(attendance.audit, "record", lambda actor, action, **kw: logged.append((action, kw["meta"])))
    registration = SimpleNamespace(pk=3, event_id=1, event=SimpleNamespace(makerspace=None))
    offers = []
    monkeypatch.setattr(attendance, "close_waiting_offer", lambda row, *, actor: offers.append(row))
    attendance.clear_for_new_place(registration, actor=None)
    assert offers == [registration]  # screens-05-r3 F1
    assert removed and logged == [("event.attendance.reply_cleared",
                                   {"event_id": 1, "registration_id": 3, "answer": "no", "effect": "released"})]


def _sweepable(monkeypatch, event, offer):
    monkeypatch.setattr(maintenance, "maintenance_boundary", lambda event_id: nullcontext(SimpleNamespace(event=event)))
    monkeypatch.setattr(maintenance, "HackathonApplication", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(order_by=lambda *a: [offer]),
        select_for_update=lambda: SimpleNamespace(get=lambda **kw: offer))))
    monkeypatch.setattr(admission_rsvp, "subject_applications_locked", lambda app: (None, []))
    monkeypatch.setattr(maintenance, "record", lambda *a, **kw: None)
    monkeypatch.setattr(maintenance, "notice", lambda *a: None)
    monkeypatch.setattr(maintenance, "_return_frozen_time", lambda ctx: None)


@pytest.mark.parametrize(("starts_in", "renewed_before", "count"), [(2, False, 1), (2, True, 0), (-1, False, 0)])
def test_a_renewal_happens_once_and_never_past_the_start(monkeypatch, starts_in, renewed_before, count):
    now = timezone.now()
    offer = SimpleNamespace(pk=4, state="offered", rsvp_due_at=now - timedelta(days=9), version=2, save=lambda: None)
    event = SimpleNamespace(status="published", starts_at=now + timedelta(hours=starts_in))
    _sweepable(monkeypatch, event, offer)
    monkeypatch.setattr(maintenance, "_renewed_before", lambda ctx, app: renewed_before)
    assert maintenance.renew_missed_offers(event_id=1) == count
    assert not count or offer.rsvp_due_at == event.starts_at


@pytest.mark.parametrize(("status", "quiet"), [("completed", True), ("published", False)])
def test_offers_of_finished_events_close_without_mail(monkeypatch, status, quiet):
    now = timezone.now()
    offer = SimpleNamespace(pk=4, state="offered", cohort_id=None)
    event = SimpleNamespace(status=status, ends_at=now + timedelta(days=1))
    told = []
    _sweepable(monkeypatch, event, offer)
    monkeypatch.setattr(admission_rsvp, "end_group_locked", lambda ctx, rows, state, **kw: told.append(kw["quiet"]))
    monkeypatch.setattr(admission_promotion, "promote_after_release", lambda ctx, **_more: None)
    assert maintenance.expire_due(event_id=1) == 1 and told == [quiet]


@pytest.mark.parametrize("broken", ["freeze", "renewal", "expiry"])
def test_any_failing_step_is_reported_and_offers_are_still_handled(monkeypatch, broken):
    sent, ran = [], {}
    monkeypatch.setattr(operation_failure_policy, "safely", lambda **kw: sent.append(kw))

    def step(name):
        def call(**options):
            ran[name] = options
            if name == broken:
                raise RuntimeError("boom")
        return call

    config = SimpleNamespace(event_id=7, event=SimpleNamespace(makerspace_id=5))
    tasks_programme._close_offers(config, step("freeze"), step("renewal"), step("expiry"))
    assert set(ran) == {"freeze", "renewal", "expiry"}
    assert ran["expiry"].get("keep_missed", False) is (broken == "renewal")
    assert [(s["event"], s["about_space"], "recovered" in s) for s in sent] == [("event_offer_expiry_failed", 5, False)]


def test_missed_offers_are_not_expired_while_their_renewal_fails(monkeypatch):
    asked = []

    class Rows(list):
        def filter(self, **kw):
            asked.append(kw)
            return self

        def order_by(self, *a):
            return self

    event = SimpleNamespace(status="published", ends_at=timezone.now() + timedelta(days=1))
    _sweepable(monkeypatch, event, None)
    monkeypatch.setattr(maintenance, "HackathonApplication", SimpleNamespace(objects=Rows()))
    monkeypatch.setattr(admission_promotion, "promote_after_release", lambda ctx, **_more: None)
    assert maintenance.expire_due(event_id=1, keep_missed=True) == 0
    assert asked[-1]["rsvp_due_at__gt"] < timezone.now() - timedelta(minutes=55)
