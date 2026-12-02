"""D15 notice proofs, machine job flow (a): quoted, quote_approved, quote_declined, quote_expired.

Each test drives the real workflow seam (`service_workflow_review` / the job-flow sweep) and reads the
`machines.job` NotificationEnvelope rows the producer wrote: exact recipients per audience, then a refused or
replayed transition that must leave them unchanged.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.machines import service_workflow_review as review
from apps.machines.job_sweeps import run_job_flow_sweep
from apps.machines.models import MachineServiceRequest
from apps.machines.service_errors import ServiceInvalidTransition
from apps.machines.service_workflow import reject
from apps.payments.pricing.errors import PriceChanged
from tests.machines.d15_jobs_helpers import heard, nobody, priced
from tests.machines.eta_helpers import job, owner, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_machines]
S = MachineServiceRequest.Status


@pytest.fixture(autouse=True)
def _inline_fanout(settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False


def test_quoted_notifies_the_owner_and_the_staff_once_and_a_refused_quote_notifies_nobody():
    w = priced(world("d15-quoted"))
    member = owner("d15-quoted-m")
    row = job(w, member=member)
    assert heard(w.space, "quoted") == nobody()
    row = review.send_quote(row, w.staff, estimated_minutes=30)
    assert row.status == S.QUOTED
    assert heard(w.space, "quoted", source=row.pk) == {"requester": [member.pk], "staff": [w.staff.pk]}
    # A rejected job is terminal: quoting it is refused and tells nobody.
    dead = job(w, member=member)
    reject(dead, w.staff, reason="Not something we can make")
    with pytest.raises(ServiceInvalidTransition):
        review.send_quote(dead, w.staff, estimated_minutes=30)
    assert heard(w.space, "quoted", source=dead.pk) == nobody()
    assert heard(w.space, "quoted") == {"requester": [member.pk], "staff": [w.staff.pk]}


def test_quote_approved_notifies_owner_and_staff_once_and_a_wrong_digest_or_replay_notifies_nobody():
    w = priced(world("d15-approved"))
    member = owner("d15-approved-m")
    row = review.send_quote(job(w, member=member), w.staff, estimated_minutes=30)
    with pytest.raises(PriceChanged):
        review.approve_quote(row, member, digest="0" * 64)
    assert heard(w.space, "quote_approved") == nobody()
    row = review.approve_quote(row, member, digest=row.quote_digest)
    assert row.status == S.ACCEPTED
    full = {"requester": [member.pk], "staff": [w.staff.pk]}
    assert heard(w.space, "quote_approved", source=row.pk) == full
    with pytest.raises(ServiceInvalidTransition):
        review.approve_quote(row, member, digest=row.quote_digest)
    assert heard(w.space, "quote_approved") == full


def test_quote_declined_notifies_the_staff_only_and_a_stranger_or_replayed_decline_notifies_nobody():
    w = priced(world("d15-declined"))
    member, stranger = owner("d15-declined-m"), owner("d15-declined-x")
    row = review.send_quote(job(w, member=member), w.staff, estimated_minutes=10)
    with pytest.raises(ServiceInvalidTransition):
        review.decline_quote(row, stranger)
    assert heard(w.space, "quote_declined") == nobody()
    row = review.decline_quote(row, member)
    assert row.status == S.CANCELLED
    only_staff = {"requester": [], "staff": [w.staff.pk]}
    assert heard(w.space, "quote_declined", source=row.pk) == only_staff
    with pytest.raises(ServiceInvalidTransition):
        review.decline_quote(row, member)
    assert heard(w.space, "quote_declined") == only_staff


def test_quote_expired_notifies_owner_and_staff_once_per_expired_quote_and_the_sweep_replay_adds_none():
    w = priced(world("d15-expired"))
    member = owner("d15-expired-m")
    stale = review.send_quote(job(w, member=member), w.staff, estimated_minutes=10)
    live = review.send_quote(job(w, member=member), w.staff, estimated_minutes=10)
    MachineServiceRequest.objects.filter(pk=stale.pk).update(quote_expires_at=timezone.now() - timedelta(minutes=1))
    assert run_job_flow_sweep()["quote_expired"] == 1
    stale.refresh_from_db()
    live.refresh_from_db()
    assert (stale.status, live.status) == (S.CANCELLED, S.QUOTED)
    assert heard(w.space, "quote_expired", source=stale.pk) == {"requester": [member.pk], "staff": [w.staff.pk]}
    # The quote that has not expired yet is left alone: no notice, still quoted.
    assert heard(w.space, "quote_expired", source=live.pk) == nobody()
    # Replaying the sweep finds nothing left to expire and writes no second notice.
    assert run_job_flow_sweep().get("quote_expired", 0) == 0
    assert heard(w.space, "quote_expired") == {"requester": [member.pk], "staff": [w.staff.pk]}
