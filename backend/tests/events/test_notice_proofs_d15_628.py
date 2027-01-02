"""D15 (decision 628): four silent events transitions now notify, each once per real transition and never on a refusal or replay.

(1) revoking an event staff grant sends the mandatory authority-loss notice to the delegate (605(a));
(2) an attendance correction that revokes certificates sends certificate_revoked to each affected holder;
(3) recording a non-cash prize as fulfilled tells the winner; (4) opening the feedback survey tells the attendees.
"""
import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.authority_notices import SOURCE as AUTHORITY_SOURCE
from apps.accounts.models import User
from apps.events import services, services_staff_grants
from apps.events.exceptions import EventInvalidTransition
from apps.events.models import EventAttendanceCertificate, EventFeedbackResponse, EventRegistration
from apps.events.services_certificates import create_pending
from apps.events.services_feedback import close_survey, configure_survey, open_survey
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_email import EmailLog
from tests.events.collab_helpers import make_staff
from tests.events.manual_grant_fixture import create_manual_grant
from tests.events.test_postevent_feedback import QUESTION, ended_event, registration
from tests.events.ticketing_helpers import event_space, open_event
from tests.hackmoney_local.helpers import command, world  # noqa: F401
from tests.hackmoney_local.prize_helpers import winning_award
from tests.member_submission import active_member_client

pytestmark = [pytest.mark.area_events, pytest.mark.area_notifications]


# (1) event staff grant revoked ---------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_revoking_an_event_staff_grant_sends_the_authority_loss_notice_once_to_the_delegate(monkeypatch):
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", lambda *args: None)
    space = event_space("d628-grant")
    manager = make_staff(space)
    event = open_event(space)
    delegate = User.objects.create_user("d628-delegate", email="delegate@example.test", email_verified_at=timezone.now())
    bystander = User.objects.create_user("d628-bystander", email="bystander@example.test", email_verified_at=timezone.now())
    grant = create_manual_grant(makerspace=space, event=event, user=delegate, granted_by=manager, permissions=["check_in"])
    sent = EmailLog.objects.filter(source_kind=AUTHORITY_SOURCE, event="staff_role_revoked")
    assert sent.count() == 0
    with pytest.raises((PermissionDenied, ValidationError)):  # a refusal changes nothing and tells nobody
        services_staff_grants.revoke_grant(grant, actor=bystander)
    assert sent.count() == 0
    services_staff_grants.revoke_grant(grant, actor=manager)
    assert list(sent.values_list("recipient_id", "event")) == [(delegate.pk, "staff_role_revoked")]
    try:
        services_staff_grants.revoke_grant(grant, actor=manager)  # a replay either returns quietly or is refused
    except (PermissionDenied, ValidationError):
        pass
    assert list(sent.values_list("recipient_id", flat=True)) == [delegate.pk]


# (2) attendance correction revokes certificates ----------------------------------------------------------------------

def attended_with_certificate(slug):
    event = ended_event(slug)
    configure_survey(event, actor=None, title="How was it?", thank_you_text="Thanks", questions=[QUESTION],
                     certificate_enabled=True)
    open_survey(event, actor=None)
    member, _client = active_member_client(event.makerspace, slug + "-member")
    actor = make_staff(event.makerspace, slug + "-staff")
    row = registration(event, member, EventRegistration.Status.REGISTERED)
    attended = services.mark_attended(row, actor=actor)
    response = EventFeedbackResponse.objects.create(survey=event.feedback_survey, registration=attended,
        answers_snapshot='{"version":1,"answers":[]}', certificate_requested=True)
    certificate = create_pending(response)
    certificate.status = EventAttendanceCertificate.Status.RENDERING
    certificate.save(update_fields=["status"])
    certificate.status = EventAttendanceCertificate.Status.ACTIVE
    certificate.size_bytes, certificate.sha256, certificate.rendered_at = 10, "a" * 64, timezone.now()
    certificate.save(update_fields=["status", "size_bytes", "sha256", "rendered_at"])
    return event, member, actor, attended, certificate


@pytest.mark.django_db
def test_an_attendance_correction_tells_each_certificate_holder_once_and_a_refusal_none(settings, django_capture_on_commit_callbacks):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    event, member, actor, attended, certificate = attended_with_certificate("d628-correction")
    told = NotificationEnvelope.objects.filter(makerspace=event.makerspace, event="certificate_revoked")
    assert told.count() == 0
    with django_capture_on_commit_callbacks(execute=True):
        _row, revoked = services.correct_attendance(attended, actor=actor)
    assert [item.pk for item in revoked] == [certificate.pk]
    assert list(told.values_list("event", "recipient_id", "source_id")) == [
        ("certificate_revoked", member.pk, str(certificate.pk))]
    with pytest.raises(EventInvalidTransition):  # the registration is no longer attended: nothing to correct
        with django_capture_on_commit_callbacks(execute=True):
            services.correct_attendance(attended, actor=actor)
    assert told.count() == 1


@pytest.mark.django_db
def test_an_attendance_correction_with_no_certificate_tells_nobody(settings, django_capture_on_commit_callbacks):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    event = ended_event("d628-no-certificate")
    member, _client = active_member_client(event.makerspace, "d628-plain-member")
    actor = make_staff(event.makerspace, "d628-plain-staff")
    row = registration(event, member, EventRegistration.Status.ATTENDED)
    with django_capture_on_commit_callbacks(execute=True):
        _row, revoked = services.correct_attendance(row, actor=actor)
    assert revoked == []
    assert NotificationEnvelope.objects.filter(makerspace=event.makerspace, event="certificate_revoked").count() == 0


# (3) prize recorded as fulfilled -------------------------------------------------------------------------------------

def fulfil(world, award):
    from apps.events.judging import prize_outcomes
    data = command(0, method="handed_over", happened_on="2026-11-05")
    return prize_outcomes.fulfil(world.event.pk, award.pk, actor=world.manager, data=data)


@pytest.mark.django_db(transaction=True)
def test_recording_a_prize_as_fulfilled_tells_the_winner_once_and_a_replay_none(world, settings):
    from apps.events.judging.errors import ProgrammeError
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    told = NotificationEnvelope.objects.filter(makerspace=world.space, event="prize_fulfilled")
    award, members = winning_award(world, kind="item", value_text="Pi kit", second_member=False)
    assert told.count() == 0
    assert fulfil(world, award)["kind"] == "fulfilled"
    assert list(told.values_list("event", "recipient_id")) == [("prize_fulfilled", members[0])]
    with pytest.raises(ProgrammeError) as replay:
        fulfil(world, award)
    assert replay.value.detail["code"] == "already_settled"
    assert told.count() == 1


@pytest.mark.django_db(transaction=True)
def test_a_refused_fulfilment_of_a_cash_prize_tells_nobody(world, settings):
    from apps.events.judging.errors import ProgrammeError
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    award, _members = winning_award(world, second_member=False)
    with pytest.raises(ProgrammeError) as refused:
        fulfil(world, award)
    assert refused.value.detail["code"] == "cash_prize"
    assert NotificationEnvelope.objects.filter(makerspace=world.space, event="prize_fulfilled").count() == 0


# (4) feedback survey opened ------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_opening_the_feedback_survey_tells_the_attendees_once_per_opening(settings, django_capture_on_commit_callbacks):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    event = ended_event("d628-survey")
    first, _ = active_member_client(event.makerspace, "d628-attendee-one")
    second, _ = active_member_client(event.makerspace, "d628-attendee-two")
    absent, _ = active_member_client(event.makerspace, "d628-registered-only")
    registration(event, first, EventRegistration.Status.ATTENDED)
    registration(event, second, EventRegistration.Status.ATTENDED)
    registration(event, absent, EventRegistration.Status.REGISTERED)
    configure_survey(event, actor=None, title="How was it?", thank_you_text="Thanks", questions=[QUESTION],
                     certificate_enabled=False)
    told = NotificationEnvelope.objects.filter(makerspace=event.makerspace, event="feedback_survey_opened")
    assert told.count() == 0
    with django_capture_on_commit_callbacks(execute=True):
        open_survey(event, actor=None)
    assert sorted(told.values_list("recipient_id", flat=True)) == sorted([first.pk, second.pk])
    with pytest.raises(EventInvalidTransition):  # already open: a replay tells nobody
        with django_capture_on_commit_callbacks(execute=True):
            open_survey(event, actor=None)
    assert told.count() == 2
    close_survey(event, actor=None)
    with django_capture_on_commit_callbacks(execute=True):
        open_survey(event, actor=None)  # a new opening is a new transition
    assert told.count() == 4


@pytest.mark.django_db
def test_a_survey_that_cannot_open_yet_tells_nobody(settings, django_capture_on_commit_callbacks):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    from datetime import timedelta
    event = ended_event("d628-too-early", starts_at=timezone.now() + timedelta(days=1), ends_at=timezone.now() + timedelta(days=2))
    member, _ = active_member_client(event.makerspace, "d628-early-member")
    registration(event, member, EventRegistration.Status.ATTENDED)
    configure_survey(event, actor=None, title="How was it?", thank_you_text="", questions=[QUESTION], certificate_enabled=False)
    with pytest.raises(EventInvalidTransition):
        with django_capture_on_commit_callbacks(execute=True):
            open_survey(event, actor=None)
    assert NotificationEnvelope.objects.filter(makerspace=event.makerspace, event="feedback_survey_opened").count() == 0
