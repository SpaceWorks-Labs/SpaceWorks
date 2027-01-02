"""Round 21 shard 11 (decisions 627, 760): contributor maintenance sweep and role withdrawal on ``round11_r21_world.shift_world`` (New York space and event zone).

* ``tasks_contributions.maintain_tenant``  the tenant sweep claims a contributor notice once ``available_at <= now`` (INCLUSIVE) and counts it processed; a notice due 1us later waits
* ``shift_workflow.withdraw_assignment_locked``  withdrawing a mentor's role cancels a booked office hour only while ``slot.starts_at > now``; a started slot is ``work_locked`` unless
  ``allow_active`` skips it
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r21_world_census_D04 import DAY, HOUR, NS, add_shift, freeze, new_volunteer, probes, shift_world, signup
from tests.census.scenarios_census_D04 import key

_C = "events.contributions."


def maintain(invoke, case, patch):
    from apps.events.contributions.models_notices import EventContributorNotice
    w = shift_world(case, patch)
    rows = []
    for at, attempts in zip(probes(case)[1], (0, 1, 1), strict=True):
        user, role = new_volunteer(w)
        row = EventContributorNotice.objects.create(event=w.event, makerspace=w.space, kind="week", generation=1, available_at=w.end,
                                                    signup=signup(w, add_shift(w, w.end + 3 * DAY), user, role, "approved"))
        rows.append(row)
        # Approving a signup writes notices of its own: only the rows under proof are left to deliver.
        EventContributorNotice.objects.exclude(pk__in=[r.pk for r in rows]).filter(delivered_at__isnull=True).update(
            delivered_at=at)
        before = {r.pk: EventContributorNotice.objects.get(pk=r.pk).attempts for r in rows}
        counts = {"processed": 0, "failed": 0, "skipped": 0}
        freeze(patch, at)
        from django.core.cache import cache
        cache.clear()  # notices are taken in turn; each pass starts at the front
        invoke(w.space, counts)
        row.refresh_from_db()
        assert row.attempts == attempts, (case.name, at, row.attempts)  # the newest row is claimed exactly when due
        claimed = sum(EventContributorNotice.objects.get(pk=r.pk).attempts > before[r.pk] for r in rows)
        assert (counts["processed"], counts["failed"]) == (claimed, 0), (case.name, at, counts, claimed)


def _booking(w, mentor_role, slot):
    from apps.events.mentoring.models import OfficeHoursBooking
    booker, _ = new_volunteer(w)
    return OfficeHoursBooking.objects.create(event=w.event, makerspace=w.space, slot=slot, booked_by=booker, mentor_assignment=mentor_role,
                                             operation_uuid=uuid4())


def withdraw(invoke, case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.contributions.models import EventRoleAssignment, EventShift
    from apps.events.mentoring.models import OfficeHoursBooking
    from tests.events.ticketing_helpers import account
    w = shift_world(case, patch)
    mentor = account("r21-" + uuid4().hex[:10])
    role = EventRoleAssignment.objects.create(event=w.event, makerspace=w.space, posting=w.posting, member=mentor, role="mentor",
                                              state="approved", approved_by=w.issuer)
    locks = NS(event_id=w.event.pk, account_ids={mentor.pk})
    for at, started in zip(probes(case)[1], (False, True, True), strict=True):  # the slot starts AT ``end``
        slot = EventShift.objects.create(event=w.event, makerspace=w.space, posting=w.posting, kind="office_hours", mentor_assignment=role,
                                         starts_at=w.end, ends_at=w.end + HOUR, signup_deadline=w.end - HOUR, task="Census slot", capacity=0)
        booking = _booking(w, role, slot)
        freeze(patch, at)
        try:
            invoke(assignment=role, actor=mentor, event=w.event, locks=locks, allow_active=False)
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "work_locked", (case.name, at, error.detail)
            refused = True
        assert refused is started, (case.name, at)
        booking.refresh_from_db()
        assert booking.state == ("booked" if started else "cancelled"), (case.name, at, booking.state)
        invoke(assignment=role, actor=mentor, event=w.event, locks=locks, allow_active=True)  # active work is skipped, never cancelled
        booking.refresh_from_db()
        assert booking.state == ("booked" if started else "cancelled"), (case.name, at, "allow_active", booking.state)
        OfficeHoursBooking.objects.filter(pk=booking.pk).update(state="cancelled")


CASES = {
    key("events.tasks_contributions", "maintain_tenant"): callable_case(key("events.tasks_contributions", "maintain_tenant"), maintain),
    key(_C + "shift_workflow", "withdraw_assignment_locked"): callable_case(key(_C + "shift_workflow", "withdraw_assignment_locked"), withdraw),
}
DATABASE_CASES = set(CASES)
