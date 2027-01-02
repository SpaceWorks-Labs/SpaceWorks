"""backend-B01 F4: a group staff cannot promote keeps its place; the others are still offered."""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.hackathons.admission_maintenance import promote_waiters
from apps.events.hackathons.admission_models import HackathonApplication
from apps.events.hackathons.review_models import ApplicationDecision, ApplicationDecisionBatch
from tests.events.programme.admission.test_support import cmd, submitted, world  # noqa: F401
from tests.events.ticketing_helpers import account

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_staged_draft_is_skipped_and_recorded_instead_of_failing_the_command(world):
    staged = submitted(world, state="waitlisted")
    free = submitted(world, member=world.other, state="waitlisted")
    staff = account("b01-staff")
    batch = ApplicationDecisionBatch.objects.create(event=world.event, actor=staff)
    ApplicationDecision.objects.create(batch=batch, application=staged, outcome="reject",
        reason_code="panel", expected_subject_version=staged.version)
    HackathonApplication.objects.filter(pk=staged.pk).update(queue_position_at=timezone.now())

    result = promote_waiters(event_id=world.event.pk, actor=staff, data=cmd(version=world.config.version))

    assert result.state == "committed"
    states = dict(HackathonApplication.objects.values_list("pk", "state"))
    assert states == {staged.pk: "waitlisted", free.pk: "offered"}
    skipped = AuditLog.objects.get(action="event.hackathon.waitlist_group_skipped")
    assert skipped.meta["reason_code"] == "decision_already_staged"
