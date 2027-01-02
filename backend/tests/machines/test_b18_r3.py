"""backend-B18 round 3: a refunded job does not run (decision 2277), and the paths round 2 left open."""
from datetime import timedelta

import pytest
from django.db.models import QuerySet
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models import NotificationEnvelope
from apps.machines import role_scope, service_workflow_review as review, supervised, supervised_close
from apps.machines.models import CertificationGrant, MachineAccessGrant, MachineServiceRequest
from apps.machines.serializers_jobs import MemberJobSerializer
from apps.machines.job_money_gate import reevaluate_held_heads
from apps.machines.notifications_p2_service_notices import eligible, is_accepted_head
from apps.machines.service_errors import ServiceInvalidTransition
from apps.machines.service_queue_eta import queue_snapshot_for
from apps.machines.service_queue_position import queue_positions_for
from apps.machines.service_reprint_money import covers_rerun
from apps.machines.service_workflow import create_reprint, fail, start
from apps.machines.service_workflow_board import reorder
from tests.machines.b18_money import build
from tests.machines.eta_helpers import job, owner
from tests.machines.test_induction_supervised_l3a import _member, _world

pytestmark = pytest.mark.django_db
S = MachineServiceRequest.Status
REFUNDED = "payment was refunded"


def test_a_refunded_quote_waits_until_staff_run_it_free():
    w, row, _ = build("b18r3-queue", "refunded", "approved")
    assert review.promote_prepaid(row) is None  # the sweep
    with pytest.raises(ServiceInvalidTransition, match=REFUNDED):
        review.promote_prepaid(row, actor=w.staff)  # queue now without a reason
    row.refresh_from_db()
    assert row.status == S.QUOTED
    row = review.promote_prepaid(row, actor=w.staff, free_reason="Our printer ruined the first one")
    assert row.status == S.ACCEPTED
    assert AuditLog.objects.filter(action="machine_service.run_free", target_id=str(row.pk)).count() == 1
    start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)


def test_a_job_refunded_after_queueing_starts_only_once_freed():
    w, row, _ = build("b18r3-start", "refunded", "accepted")
    with pytest.raises(ServiceInvalidTransition, match=REFUNDED):
        start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    review.promote_prepaid(row, actor=w.staff, free_reason="Goodwill")
    row.refresh_from_db()
    assert start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk).status == S.IN_PROGRESS


def test_an_older_run_is_not_reprinted_free_after_a_later_member_fault():
    w, row, _ = build("b18r3-chain", "paid", "failed_space")
    rerun = create_reprint(row, w.staff)
    start(rerun, w.staff, role_scope.EXEMPT, machine_id=w.machines[1].pk)
    fail(rerun, w.staff, reason="Bad file", percent_complete=10, actual_minutes=2, consumptions=[],
         code="other", fault="member")
    row.refresh_from_db()
    assert covers_rerun(row) is False


@pytest.mark.parametrize("command", ["accept", "send_quote"])
def test_a_refunded_sent_back_job_says_to_send_it_again(command):
    from apps.machines.service_workflow import accept
    w, row, _ = build(f"b18r3-back-{command[:4]}", "refunded", "approved")
    row.status, row.quote_snapshot, row.quote_digest, row.quote_approved_at = S.PENDING, None, "", None
    row.save(update_fields=["status", "quote_snapshot", "quote_digest", "quote_approved_at"])
    with pytest.raises(ServiceInvalidTransition, match="ask the member to send it again"):
        if command == "accept":
            accept(row, w.staff, estimated_minutes=20)
        else:
            review.send_quote(row, w.staff, estimated_minutes=20)
    assert MemberJobSerializer(context={"user": w.member}).get_label(row) == "payment_refunded"


def _instructed(slug):
    w = _world(slug)
    instructor, membership = _member(w.space, f"{slug}-instructor")
    CertificationGrant.objects.create(certification_type=w.cert, membership=membership, granted_by=w.manager)
    session = supervised.open_session(w.machine, instructor)
    student, _ = _member(w.space, f"{slug}-student")
    supervised.add_supervisee(session, student, actor=instructor)
    return w, instructor, session, student


def test_revoking_access_closes_an_instructors_idle_session(monkeypatch):
    from apps.machines.access_grants_services import revoke_access
    w, instructor, session, _ = _instructed("b18r3-revoke")
    grant = MachineAccessGrant.objects.create(makerspace=w.space, member=instructor, machine=w.machine,
                                              granted_by=w.manager)
    monkeypatch.setattr(supervised, "may_instruct", lambda *_: False)  # the grant was their only right
    revoke_access(w.manager, grant)
    session.refresh_from_db()
    assert session.closed_at is not None


def test_closing_time_ends_a_session_and_its_running_use(monkeypatch):
    from apps.makerspaces import opening_hours
    w, instructor, session, student = _instructed("b18r3-close")
    use = supervised.start_use(session, student, actor=instructor)
    closes = timezone.now() + timedelta(seconds=1)
    monkeypatch.setattr(opening_hours, "closing_time", lambda *_: closes)
    assert supervised_close.settle(session, now=closes + timedelta(minutes=1))
    session.refresh_from_db()
    use.refresh_from_db()
    assert session.closed_at is not None and use.ended_at is not None


def _held_head(slug):
    """A refunded accepted job anchored first, and the next member's accepted job behind it."""
    w, first, _ = build(slug, "refunded", "accepted")
    second = job(w, member=owner(f"{slug}-next"))
    QuerySet.update(MachineServiceRequest.objects.filter(pk=second.pk), status=S.ACCEPTED, urgent=False)
    MachineServiceRequest.objects.filter(pk=first.pk).update(urgent=True)  # first in line if not held
    first.refresh_from_db()
    second.refresh_from_db()
    return w, first, second


def _next_notices(row):
    return NotificationEnvelope.objects.filter(source_id=row.pk, event="next")


def test_a_refunded_job_does_not_hold_the_head_of_its_queue():
    w, first, second = _held_head("b18r4-head")
    before = _next_notices(first).count()  # it may have been told while it was still paid

    reevaluate_held_heads()

    assert _next_notices(second).count() == 1
    assert _next_notices(first).count() == before
    assert queue_positions_for([first, second]) == {second.pk: 1}
    snapshot = queue_snapshot_for([first, second])
    assert snapshot.counts(first) is None
    assert snapshot.counts(second)["position"] == 1

    review.promote_prepaid(first, actor=w.staff, free_reason="Our mistake")
    assert queue_positions_for([first, second]) == {first.pk: 1, second.pk: 2}
    # Already told after the tick: the notice cannot be sent again, and is not sent while second.
    assert not is_accepted_head(second)
    assert not eligible(_next_notices(second).get())
    reevaluate_held_heads()
    assert _next_notices(second).count() == 1
    assert _next_notices(first).count() == 1


def test_a_job_freed_before_the_tick_keeps_the_next_member_quiet():
    w, first, second = _held_head("b18r5-early")

    review.promote_prepaid(first, actor=w.staff, free_reason="Our mistake")
    reevaluate_held_heads()

    assert not _next_notices(second).exists()
    assert _next_notices(first).count() == 1


def test_a_reorder_position_does_not_count_a_held_job():
    w, first, second = _held_head("b18r5-reorder")
    MachineServiceRequest.objects.filter(pk=first.pk).update(urgent=False, queued_at=timezone.now() - timedelta(days=2))
    MachineServiceRequest.objects.filter(pk=second.pk).update(queued_at=timezone.now() - timedelta(days=1))
    third = job(w, member=owner("b18r5-reorder-third"))
    QuerySet.update(MachineServiceRequest.objects.filter(pk=third.pk),  # past the workflow guard
                    status=S.ACCEPTED, queued_at=timezone.now() - timedelta(hours=1))
    third.refresh_from_db()

    reorder(third, w.staff, position=2)

    third.refresh_from_db()
    second.refresh_from_db()
    assert queue_positions_for([second, third]) == {second.pk: 1, third.pk: 2}
