"""D15 notice proofs, machine job flow (b): requeued, reprinted, uncollected, no_show_flagged.

Real seams only: `fail()` (the space-fault auto re-run), `create_reprint()`, `mark_uncollected()`. The
assertions read the `machines.job` / `machines.service` NotificationEnvelope rows the producers wrote.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.machines import role_scope
from apps.machines.models import MachineServiceRequest
from apps.machines.service_errors import ServiceInvalidTransition
from apps.machines.service_workflow import complete, create_reprint, fail, start
from apps.machines.service_workflow_collect import mark_uncollected
from tests.machines.d15_jobs_helpers import finished, heard, nobody
from tests.machines.eta_helpers import approved, owner, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_machines]
S = MachineServiceRequest.Status


@pytest.fixture(autouse=True)
def _inline_fanout(settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False


def test_requeued_notifies_owner_and_staff_once_for_a_space_fault_and_never_for_a_member_fault(
        django_capture_on_commit_callbacks):
    w = world("d15-requeued")
    member = owner("d15-requeued-m")
    row = approved(w, 10, created=-60, member=member)
    start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    with django_capture_on_commit_callbacks(execute=True):
        failed = fail(row, w.staff, reason="Nozzle jam", percent_complete=40, actual_minutes=4, consumptions=[],
                      code="nozzle_jam", fault="space")
    assert failed.failure_outcome == "requeued"
    full = {"requester": [member.pk], "staff": [w.staff.pk]}
    assert heard(w.space, "requeued", source=row.pk) == full
    # A member-fault failure is charged (or free), never re-run: no `requeued` notice for it.
    other = approved(w, 10, created=-5, member=member)
    start(other, w.staff, role_scope.EXEMPT, machine_id=w.machines[1].pk)
    with django_capture_on_commit_callbacks(execute=True):
        fail(other, w.staff, reason="Bad file", percent_complete=10, actual_minutes=2, consumptions=[],
             code="file_problem", fault="member")
    assert heard(w.space, "requeued", source=other.pk) == nobody()
    assert heard(w.space, "requeued") == full


def test_reprinted_notifies_owner_and_staff_once_and_a_non_terminal_job_cannot_be_reprinted():
    w = world("d15-reprinted")
    member = owner("d15-reprinted-m")
    row = approved(w, 10, created=-30, member=member)
    # An accepted (not yet run) job is not terminal: the reprint is refused and tells nobody.
    with pytest.raises(ServiceInvalidTransition):
        create_reprint(row, w.staff)
    assert heard(w.space, "reprinted", kind="machines.service") == nobody()
    start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    done = complete(row, w.staff, actual_minutes=10, consumptions=[])
    child = create_reprint(done, w.staff)
    assert child.reprint_of_id == done.pk and child.status == S.ACCEPTED
    full = {"requester": [member.pk], "staff": [w.staff.pk]}
    assert heard(w.space, "reprinted", kind="machines.service", source=child.pk) == full
    assert heard(w.space, "reprinted", kind="machines.service", source=done.pk) == nobody()
    assert heard(w.space, "reprinted", kind="machines.service") == full


def test_uncollected_notifies_owner_and_staff_once_after_fourteen_days_and_never_early_or_twice():
    w = world("d15-uncollected")
    member = owner("d15-uncollected-m")
    row = finished(w, member, 0, days_ago=3)
    with pytest.raises(ServiceInvalidTransition):
        mark_uncollected(row, w.staff)
    assert heard(w.space, "uncollected") == nobody()
    MachineServiceRequest.objects.filter(pk=row.pk).update(completed_at=timezone.now() - timedelta(days=15))
    row.refresh_from_db()
    row = mark_uncollected(row, w.staff)
    assert row.status == S.UNCOLLECTED
    full = {"requester": [member.pk], "staff": [w.staff.pk]}
    assert heard(w.space, "uncollected", source=row.pk) == full
    with pytest.raises(ServiceInvalidTransition):
        mark_uncollected(row, w.staff)
    assert heard(w.space, "uncollected") == full


def test_no_show_flagged_notifies_staff_only_on_the_third_uncollected_job_and_not_the_first_two_or_the_fourth():
    w = world("d15-noshow")
    member = owner("d15-noshow-m")
    rows = [finished(w, member, index) for index in range(4)]
    for row in rows[:2]:
        mark_uncollected(row, w.staff)
    assert heard(w.space, "no_show_flagged") == nobody()
    mark_uncollected(rows[2], w.staff)
    # Staff only: the member is never told they were flagged (#142 OQ-7, no ban).
    only_staff = {"requester": [], "staff": [w.staff.pk]}
    assert heard(w.space, "no_show_flagged", source=rows[2].pk) == only_staff
    mark_uncollected(rows[3], w.staff)
    assert heard(w.space, "no_show_flagged", source=rows[3].pk) == nobody()
    assert heard(w.space, "no_show_flagged") == only_staff
