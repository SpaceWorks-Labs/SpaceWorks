"""Lot A of the D04 missing register, shard 03: event sales, digests, attendance, charges, crew and guest passes."""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.db.models import Q
from django.http import Http404

from tests.census.round11_r40a_01_census_D04 import guest_repair
from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, no_db, nothing, row, table,
)

DAY = timedelta(days=1)


def live_addon_sales(invoke, case, patch):
    from apps.events import addons as module
    freeze(case, patch)
    paid, pending = module.EventOrder.Status.PAID, module.EventOrder.Status.PENDING

    def line(pk, status, until, released=None):
        return row(pk, kind=module.EventOrderLine.Kind.ADDON,
                   order=NS(status=status, hold=NS(released_at=released, expires_at=until)))
    table(patch, module.EventOrderLine, *[line(i, pending, case.now + step) for i, step in enumerate(STEPS)],
          line(7, paid, case.now - DAY), line(8, pending, case.now + DAY, released=case.now))
    assert [r.pk for r in invoke()] == [2, 7], case.name


def digest_still_due(invoke, case, patch):
    from apps.accounts.models import User
    from apps.events import approval_digest as module, event_authority
    from apps.events.models import Event, EventRegistration
    freeze(case, patch)
    patch.setattr(module, "module_enabled", lambda *a: True)
    patch.setattr(module, "feature_enabled", lambda *a: True)
    patch.setattr(event_authority, "can", lambda *a, **_more: True)
    table(patch, User, row(5))
    space = NS(pk=1)
    waiting = NS(status=EventRegistration.Status.PENDING_APPROVAL)
    envelope = NS(makerspace=space, recipient_id=5, context={"event_ids": [1]})
    for step, eligible in zip(STEPS, (False, False, True)):
        event = row(1, makerspace=space, status=Event.Status.PUBLISHED, ends_at=case.now + step, registrations=waiting)
        table(patch, Event, event, row(2, makerspace=NS(pk=9), status=Event.Status.PUBLISHED,
                                       ends_at=case.now + DAY, registrations=waiting))
        assert invoke(envelope) is eligible, (case.name, step)


def asked_lately(invoke, case, patch):
    from apps.events import attendance_confirmation as module
    table(patch, module.EventAttendanceRound)
    replies = Rows(*[row(i, reminded_at=case.now - module.INTERVAL + step) for i, step in enumerate(STEPS)])
    for step, inside in zip(STEPS, (False, False, True)):
        last = NS(created_at=case.now - module.INTERVAL + step)
        patch.setattr(module, "last_counting_round", lambda event: last)
        got = invoke("event", replies, case.now)
        assert [r.pk for r in got] == ([2] if inside else []), (case.name, step, [r.pk for r in got])


def delivery_round(invoke, case, patch):
    from apps.events import attendance_confirmation as module, notice_admission
    freeze(case, patch)
    patch.setattr(module, "feature_enabled", lambda *a: True)
    patch.setattr(notice_admission, "run_admitted", lambda event, work: work())
    patch.setattr(module, "_deliver_admitted", lambda round_, limit: 3)
    status = NS(PUBLISHED="published")
    for step, sent in zip(STEPS, (0, 0, 3)):
        event = NS(makerspace=None, Status=status, status="published", ends_at=case.now + step)
        table(patch, module.EventAttendanceRound, row(1, event=event, state="queued"))
        assert invoke(1) == sent, (case.name, step)


def next_send(invoke, case, patch):
    from apps.events import attendance_confirmation as module
    freeze(case, patch)
    patch.setattr(module, "_targets", lambda event, actor=None: Rows())
    table(patch, module.EventAttendanceReply)
    seen, free = [], case.now + DAY
    patch.setattr(module, "_open_and_wait", lambda event, replies, now: seen.append(now) or (Rows(), free))
    assert invoke("event", "actor") == free and seen == [case.now], case.name


def team_events(invoke, case, patch):
    from apps.events import charge_sweep as module
    since = case.now
    event = lambda pk, ends, space="own": row(pk, makerspace=space, ends_at=ends, status="published")
    table(patch, module.Event, *[event(i, since + step) for i, step in enumerate(STEPS)], event(9, since + DAY, "other"))
    assert [r.pk for r in invoke("own", since=since)] == [1, 2], case.name


def unraised_teams(invoke, case, patch):
    from apps.events import charge_sweep as module, programme_charges
    from apps.events.hackathons import team_payments
    since = case.now
    note = lambda team, at, space="own": row(team, makerspace=space, action=module.TEAM_DUE,
                                            created_at=at, target_id=str(team))
    table(patch, module.AuditLog, *[note(i + 1, since + step) for i, step in enumerate(STEPS)],
          note(9, since, "other"))

    class Events(Rows):
        def distinct(self):
            return self
    patch.setattr(module, "_team_events", lambda space, **kw: Events("event"))
    patch.setattr(team_payments, "missing_charges", lambda event: [NS(pk=pk) for pk in (1, 2, 3, 9)])
    patch.setattr(programme_charges, "find_charge", lambda *a, **_more: None)
    assert [ref for ref, _raise in invoke("own", since=since)] == [("team_registration", 2), ("team_registration", 3)]


def shift_opens(invoke, case, patch):
    freeze(case, patch)
    current = NS(permission_preset=[], approval_required=False, state="open", closes_at=None)
    for opens, expected in ((case.now - EDGE, True), (case.now, True), (case.now + EDGE, False)):
        current.closes_at = case.now + DAY
        assert bool(invoke(([], False, "open", opens), current, "closes_at")) is expected, (case.name, opens)
    for step, expected in zip(STEPS, (False, False, True)):
        current.closes_at = case.now + step
        assert bool(invoke(([], False, "open", case.now - DAY), current, "closes_at")) is expected, (case.name, step)


def no_show(invoke, case, patch):
    from apps.events.contributions import projections as module
    freeze(case, patch)
    patch.setattr(module, "shift", lambda row, **_more: {})
    patch.setattr(module, "signup", lambda item, owner=True: {"allowed_actions": [], "attendance": "scheduled"})
    signups = Rows(row(1, state="approved", queue_at=case.now, member_id=2))
    fields = dict.fromkeys(("signup_deadline", "mentor_assignment_id", "grace_minutes", "waitlist_enabled",
                            "approval_required", "requirements", "permission_preset"))
    for step in STEPS:
        got = invoke(NS(signups=signups, ends_at=case.now - step, **fields), NS(pk=1))
        # ends_at = now - step: an ending still ahead (step < 0) offers nothing.
        offered = step >= ZERO
        assert ("no-show" in got["signups"][0]["allowed_actions"]) is offered, (case.name, step)


def public_crew(invoke, case, patch):
    from apps.events import website_visibility
    from apps.events.contributions import views_crew as module
    from apps.makerspaces import editions, platform
    freeze(case, patch)
    patch.setattr(editions, "require_public_surface", nothing)
    patch.setattr(website_visibility, "public_q", lambda *_rest: Q(public=True))
    patch.setattr(platform, "feature_enabled", lambda *a: False)

    def found(queryset, **lookups):
        rows = queryset.filter(**lookups)
        if not rows:
            raise Http404
        return rows.first()
    patch.setattr(module, "get_object_or_404", found)
    patch.setattr(module, "servable_queryset", lambda queryset, relation: queryset)
    for step, shown in zip(STEPS, (False, True, True)):
        table(patch, module.Event, row(1, public_token="t", public=True, status="published",
                                       ends_at=case.now + step, makerspace=None))
        if shown:
            assert invoke(None, None, "t").data == [], (case.name, step)
        else:
            with pytest.raises(Http404):
                invoke(None, None, "t")


def moved_pass(invoke, case, patch):
    from apps.events import guest_pass_event_changes, guest_pass_reconcile as module, guest_pass_registration, models
    from apps.makerspaces import guest_pass_issue, models as space_models
    no_db(patch)
    patch.setattr(module, "lock_makerspaces", nothing)
    patch.setattr(guest_pass_registration, "_checked_in", lambda p: False)
    patch.setattr(guest_pass_registration, "_holds_items", lambda p: False)
    moved = []
    patch.setattr(guest_pass_event_changes, "_rewindow", lambda event, p: moved.append(p.pk) or True)
    ends = case.now + DAY
    event = NS(status="published", starts_at=case.now, ends_at=ends, equipment_return_hours=0, makerspace="own")
    window = guest_pass_issue.event_window(event.starts_at, event.ends_at, 0)
    table(patch, models.EventRegistration, row(2, event_id=1, event=event, member_id=7, status="registered"))
    for step in STEPS:
        for start, end in ((window[0] + step, window[1]), (window[0], window[1] + step)):
            table(patch, space_models.GuestPass, row(5, makerspace=NS(pk=1), holder_id=7, operation_id="event-1-reg-2",
                  status=space_models.GuestPass.LIVE_STATUSES[0], valid_from=start, valid_until=end))
            space = space_models.GuestPass.objects.rows[0].makerspace
            event.makerspace = space
            assert invoke(space, 5) is (step != ZERO), (case.name, step)
            assert invoke(NS(pk=99), 5) is False


def pass_instants(invoke, case, patch):
    from apps.events import guest_pass_reconcile as module
    from apps.makerspaces import platform
    from apps.tenant_migration import space_history
    freeze(case, patch)
    patch.setattr(platform, "feature_enabled", lambda *a: True)
    seen = []
    patch.setattr(module, "_correct_live", lambda space, here: 0)
    patch.setattr(module, "_issue_missing", lambda space, **kw: seen.append(kw) or 0)
    floor = case.now - timedelta(days=7)  # the lookback, as a number: a changed length fails too
    for here, since in ((None, floor), (floor - EDGE, floor), (floor + EDGE, floor + EDGE)):
        patch.setattr(space_history, "here_since", lambda space: here)
        assert invoke("own") == 0 and seen.pop() == {"now": case.now, "since": since, "limit": 200}, (case.name, here)


def pass_window_and_repair(invoke, case, patch):
    from apps.events import guest_pass_reconcile as module
    with patch.context() as inner:
        pass_instants(invoke, case, inner)
    # The repair left the source inventory when the window became its argument: the rule is proven with its caller.
    guest_repair(module._issue_missing, case, patch)


def renewed_already(invoke, case, patch):
    from apps.events.hackathons import admission_maintenance as module
    offered = case.now
    app = NS(pk=3, _meta=NS(label_lower="events.application"), offered_at=offered)
    ctx = NS(event=NS(makerspace="own"))
    log = lambda at, space="own": row(1, makerspace=space, action="event.hackathon.rsvp_extended", created_at=at,
                                     target_type="events.application", target_id="3",
                                     meta=NS(reason_code="sweep_missed"))
    for step, found in zip(STEPS, (False, True, True)):
        table(patch, module.AuditLog, log(offered + step), log(offered + DAY, "other"))
        assert invoke(ctx, app) is found, (case.name, step)


class _Application(NS):
    def save(self):
        self.saved.append(self.rsvp_due_at)


def _application(pk, event, offered, due):
    return _Application(pk=pk, id=pk, event=event, state="offered", offered_at=offered, rsvp_due_at=due,
                        version=1, saved=[], _meta=NS(label_lower="events.application"))


def _admission(patch, module):
    from apps.events.hackathons import admission_rsvp
    patch.setattr(admission_rsvp, "subject_applications_locked", lambda app: (None, [app]))
    patch.setattr(module, "record", nothing)
    patch.setattr(module, "notice", nothing)


def frozen_time(invoke, case, patch):
    from apps.events.hackathons import admission_maintenance as module
    _admission(patch, module)
    closed, reopened = case.now, case.now + DAY
    event = NS(makerspace="own", starts_at=case.now + 30 * DAY)
    table(patch, module.SourceMigrationGate, row(1, makerspace="own", state="open", reopened_at=reopened))
    apps = [_application(i, event, closed - DAY, closed + step) for i, step in enumerate(STEPS)]
    late = _application(7, event, closed + EDGE, closed + DAY)
    table(patch, module.HackathonApplication, *apps, late)
    log = lambda action, at, meta: row(1, makerspace="own", action=action, created_at=at, meta=meta,
                                      target_type="", target_id="")
    table(patch, module.AuditLog, log("tenant_migration.source_gate_closed", closed, {"purpose": "migration"}))
    invoke(NS(event=event))
    moved = [a.pk for a in apps + [late] if a.saved]
    assert moved == [2], (case.name, moved)
    assert apps[2].rsvp_due_at == closed + EDGE + DAY
    # The returned time never runs past the event's start.
    event.starts_at = closed + DAY / 2
    held = _application(8, event, closed - DAY, closed + EDGE)
    table(patch, module.HackathonApplication, held)
    invoke(NS(event=event))
    assert held.saved == [event.starts_at], (case.name, held.saved)


def missed_offers(invoke, case, patch):
    from contextlib import nullcontext
    from apps.events.hackathons import admission_maintenance as module
    freeze(case, patch)
    _admission(patch, module)
    event = NS(makerspace="own", status="published", starts_at=case.now + 30 * DAY)
    patch.setattr(module, "maintenance_boundary", lambda event_id: nullcontext(NS(event=event)))
    patch.setattr(module, "_return_frozen_time", nothing)
    patch.setattr(module, "_renewed_before", lambda ctx, app: False)
    limit = case.now - module.MISSED_AFTER
    apps = [_application(i, event, None, limit + step) for i, step in enumerate(STEPS)]
    table(patch, module.HackathonApplication, *apps)
    assert invoke(event_id=1) == 2 and [a.pk for a in apps if a.saved] == [0, 1], case.name
    assert apps[0].rsvp_due_at == min(case.now + module.FRESH_PERIOD, event.starts_at)
    # An event that has started, or starts now, renews nothing; one about to start caps the new time at its start.
    for step, renewed in zip(STEPS, (0, 0, 2)):
        event.starts_at = case.now + step
        apps = [_application(i, event, None, limit + at) for i, at in enumerate(STEPS)]
        table(patch, module.HackathonApplication, *apps)
        assert invoke(event_id=1) == renewed, (case.name, step)
        assert [a.rsvp_due_at for a in apps if a.saved] == [event.starts_at] * renewed, (case.name, step)


def skipped_group(invoke, case, patch):
    from apps.events.hackathons import admission_promotion as module
    freeze(case, patch)
    seen = []
    patch.setattr(module, "record", lambda ctx, action, app, **kw: seen.append(kw["waiting_seconds"]))
    for step in STEPS:
        app = NS(pk=4, cohort_id=None, queue_at=case.now - timedelta(seconds=10) + step)
        assert invoke("ctx", app, 2, "full")["subject_id"] == 4
    assert seen == [10, 10, 9], (case.name, seen)


CASES = dict((
    case_of("events.addons", "_live_sales", live_addon_sales),
    case_of("events.approval_digest", "digest_eligible", digest_still_due),
    case_of("events.attendance_confirmation", "_asked_lately", asked_lately),
    case_of("events.attendance_confirmation", "deliver_round", delivery_round),
    case_of("events.attendance_confirmation", "next_send_at", next_send),
    case_of("events.charge_sweep", "_team_events", team_events),
    case_of("events.charge_sweep", "_unraised_teams", unraised_teams),
    case_of("events.contributions.management_workflow", "_opens", shift_opens),
    case_of("events.contributions.projections", "admin_shift", no_show),
    case_of("events.contributions.views_crew", "PublicCrewView.get", public_crew),
    case_of("events.guest_pass_reconcile", "_correct", moved_pass),
    case_of("events.guest_pass_reconcile", "reconcile_space", pass_window_and_repair),
    case_of("events.hackathons.admission_maintenance", "_renewed_before", renewed_already),
    case_of("events.hackathons.admission_maintenance", "_return_frozen_time", frozen_time),
    case_of("events.hackathons.admission_maintenance", "renew_missed_offers", missed_offers),
    case_of("events.hackathons.admission_promotion", "skipped_group_locked", skipped_group),
))
