"""Round 21 shard 03 (decisions 627, 760): contributor notices, posting audience, shift attendance and the management windows on ``round11_r21_world.shift_world``.

* ``notifications.sweep`` / ``deliver_one``  a notice is claimed once ``available_at <= now`` and its previous claim lapsed (``claim_until > now`` blocks, STRICT); a failed
  delivery retries at exactly ``now + 30 * 2**attempts`` seconds
* ``audience_adapter.require_role_audience``  a posting is visible only inside ``opens_at <= now < closes_at`` (open INCLUSIVE, close EXCLUSIVE)
* ``views_public.VolunteerPostingPublicView.get``  the public list applies the same window (``opens_at <= now``, ``closes_at > now``)
* ``attendance_workflow.command.mutate``  self check-in opens ``grace`` minutes before the start (INCLUSIVE) and closes at the shift end (EXCLUSIVE)
* ``management_workflow.save_shift.mutate`` / ``save_posting.mutate``  a shift must lie inside ``event.starts_at <= start < end <= event.ends_at``; a posting must close by the event end
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r21_world_census_D04 import (
    DAY, EDGE, HOUR, add_shift, freeze, new_volunteer, probes, shift_world, signup, staff_payload)
from tests.census.scenarios_census_D04 import key

_C = "events.contributions."


def _notice(w, user_signup, **values):
    from apps.events.contributions.models_notices import EventContributorNotice
    return EventContributorNotice.objects.create(event=w.event, makerspace=w.space, signup=user_signup, kind="week", generation=1, **values)


def _fresh_notice(w, **values):
    user, role = new_volunteer(w)
    return _notice(w, signup(w, add_shift(w, w.end + 3 * DAY), user, role, "approved"), **values)


def _claim_proof(patch, case, w, run):
    """Per probe a fresh notice that is due AT ``end`` (first check) / whose claim lapses AT ``end`` (second check)."""
    for field, expected in (("available_at", (0, 1, 1)), ("claim_until", (0, 1, 1))):
        for at, attempts in zip(probes(case)[1], expected, strict=True):
            values = {"available_at": w.end} if field == "available_at" else {"available_at": w.end - DAY, "claim_until": w.end}
            row = _fresh_notice(w, **values)
            freeze(patch, at)
            run(row)
            row.refresh_from_db()
            assert row.attempts == attempts, (case.name, field, at, row.attempts)
            if attempts:  # no delivery port in the double: the claim fails and retries at now + 30 * 2**1 seconds
                assert (row.delivered_at, row.available_at) == (None, at + timedelta(seconds=60)), (case.name, field, at)


def sweep(invoke, case, patch):
    w = shift_world(case, patch)
    _claim_proof(patch, case, w, lambda row: invoke(limit=100))


def deliver_one(invoke, case, patch):
    w = shift_world(case, patch)
    _claim_proof(patch, case, w, lambda row: invoke(row.pk))


def role_audience(invoke, case, patch):
    from django.http import Http404
    from apps.events.contributions.models import EventRolePosting
    w = shift_world(case, patch)
    for field, hidden in (("opens_at", (True, False, False)), ("closes_at", (False, True, True))):
        for at, gone in zip(probes(case)[1], hidden, strict=True):
            values = {"opens_at": w.end, "closes_at": w.end + DAY} if field == "opens_at" else {"opens_at": w.end - DAY, "closes_at": w.end}
            EventRolePosting.objects.filter(pk=w.posting.pk).update(visibility="public", state="open", **values)
            freeze(patch, at)
            try:
                invoke(actor_id=w.users[0].pk, event_id=w.event.pk, posting_id=w.posting.pk)
                refused = False
            except Http404:
                refused = True
            assert refused is gone, (case.name, field, at)


def public_postings(invoke, case, patch):
    from rest_framework.test import APIRequestFactory
    from apps.events.contributions.models import EventRolePosting
    from apps.events.contributions.views_public import VolunteerPostingPublicView
    from apps.events.models import Event
    w = shift_world(case, patch)
    Event.objects.filter(pk=w.event.pk).update(page_state="live", is_public=True, status="published")
    for field, listed in (("opens_at", (False, True, True)), ("closes_at", (True, False, False))):
        for at, present in zip(probes(case)[1], listed, strict=True):
            values = {"opens_at": w.end, "closes_at": w.end + DAY} if field == "opens_at" else {"opens_at": w.end - DAY, "closes_at": w.end}
            EventRolePosting.objects.filter(pk=w.posting.pk).update(visibility="public", state="open", **values)
            freeze(patch, at)
            response = VolunteerPostingPublicView.as_view()(APIRequestFactory().get("/"), public_token=w.event.public_token)
            assert response.status_code == 200, (case.name, field, at, response.status_code)
            assert (response.data["count"] == 1) is present, (case.name, field, at, response.data)


def attendance(case, patch):
    from apps.events.contributions import attendance_workflow
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.contributions.models import EventShiftAttendance
    w = shift_world(case, patch)
    grace = timedelta(minutes=15)

    def check_in(shift_start, shift_end, at):
        user, role = new_volunteer(w)
        shift = add_shift(w, shift_start, length=shift_end - shift_start)
        row = signup(w, shift, user, role, "approved")
        EventShiftAttendance.objects.create(signup=row, event=w.event, makerspace=w.space)
        freeze(patch, at)
        try:
            attendance_workflow.command(actor=user, event_id=w.event.pk, signup_id=row.pk, payload=staff_payload(row), action="check_in")
            return True
        except ProgrammeError as error:
            assert error.detail["code"] in ("invalid_interval", "shift_not_started"), (case.name, at, error.detail)
            return False
    for at, allowed in zip(probes(case)[1], (False, True, True), strict=True):  # the window opens at start - grace = ``end``
        assert check_in(w.end + grace, w.end + 4 * HOUR, at) is allowed, (case.name, "opens", at)
    for at, allowed in zip(probes(case)[1], (True, False, False), strict=True):  # and closes at the shift end = ``end``
        assert check_in(w.end - 2 * HOUR, w.end, at) is allowed, (case.name, "closes", at)


def save_shift(case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.events.contributions import management_workflow
    w = shift_world(case, patch)
    start, end = w.event.starts_at, w.event.ends_at

    def attempt(starts, ends):
        payload = {"operation_id": uuid4(), "expected_version": 0, "posting_id": w.posting.pk, "starts_at": starts, "ends_at": ends,
                   "signup_deadline": starts, "task": "Census window", "capacity": 0}
        try:
            management_workflow.save_shift(actor=w.issuer, event_id=w.event.pk, payload=payload)
            return True
        except ValidationError as error:
            assert "starts_at" in error.detail, (case.name, error.detail)
            return False
    freeze(patch, w.end)
    assert attempt(start, start + HOUR) is True, (case.name, "starts exactly at the event start")
    assert attempt(start - EDGE, start + HOUR) is False, (case.name, "starts 1us before the event")
    assert attempt(end - HOUR, end) is True, (case.name, "ends exactly at the event end")
    assert attempt(end - HOUR, end + EDGE) is False, (case.name, "ends 1us after the event")
    assert attempt(start, start) is False, (case.name, "empty interval")


def save_posting(case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.events.contributions import management_workflow
    from apps.events.contributions.models import EventRolePosting
    w = shift_world(case, patch)
    end = w.event.ends_at
    freeze(patch, w.end)
    for closes, ok in ((end, True), (end + EDGE, False), (end - EDGE, True)):
        row = EventRolePosting.objects.get(pk=w.posting.pk)
        payload = {"operation_id": uuid4(), "expected_version": row.version, "closes_at": closes}
        try:
            management_workflow.save_posting(actor=w.issuer, event_id=w.event.pk, payload=payload, posting_id=row.pk)
            saved = True
        except ValidationError as error:
            assert "closes_at" in error.detail, (case.name, error.detail)
            saved = False
        assert saved is ok, (case.name, closes)


def _k(module, name):
    return key(_C + module, name)


CASES = {
    _k("notifications", "sweep"): callable_case(_k("notifications", "sweep"), sweep),
    _k("notifications", "deliver_one"): callable_case(_k("notifications", "deliver_one"), deliver_one),
    _k("audience_adapter", "require_role_audience"): callable_case(_k("audience_adapter", "require_role_audience"), role_audience),
    _k("views_public", "VolunteerPostingPublicView.get"): callable_case(_k("views_public", "VolunteerPostingPublicView.get"), public_postings),
    _k("attendance_workflow", "command.mutate"): attendance,
    _k("management_workflow", "save_shift.mutate"): save_shift,
    _k("management_workflow", "save_posting.mutate"): save_posting,
}
DATABASE_CASES = set(CASES)
