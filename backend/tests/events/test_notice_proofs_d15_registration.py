"""D15 (decision 626): `registration_waitlisted` (to the waitlisted registrant) and `attendance_replied` (to staff)."""
import pytest

from apps.events import attendance_confirmation
from apps.events.exceptions import DuplicateRegistration
from apps.events.hackathons.admission_errors import ProgrammeError
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.collab_helpers import make_event, make_member, make_space
from tests.events.test_registration_cancel_api import register, registrar
from tests.l21a_local.test_attendance_and_reaccept import ask, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def test_a_full_event_waitlists_the_registrant_and_tells_only_them_once(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space = make_space("d15-waitlist")
    event = make_event(space, is_public=True)
    event.capacity = 1
    event.save(update_fields=["capacity"])
    first, second = make_member(space, "d15-wl-first"), make_member(space, "d15-wl-second")
    mine = NotificationEnvelope.objects.filter(makerspace=space, event="registration_waitlisted", audience="requester")
    held = register(event, first)
    assert held.status == "registered"
    assert list(mine) == []  # a seat holder is told "created", never "waitlisted"
    waiting = register(event, second)
    assert waiting.status == "waitlisted"
    assert list(mine.values_list("event", "recipient_id")) == [("registration_waitlisted", second.pk)]
    # The service refuses a bare duplicate (DuplicateRegistration, tests/events/test_services.py); the idempotent
    # replay is the member route's `repair_duplicate=True` (views_public.py), which returns the existing standing.
    with pytest.raises(DuplicateRegistration):
        register(event, second)
    from apps.events import services
    replay = services.register(event, member=second, actor=second, repair_duplicate=True)
    assert replay.pk == waiting.pk and replay.status == "waitlisted"
    assert list(mine.values_list("event", "recipient_id")) == [("registration_waitlisted", second.pk)]


def test_a_no_reply_tells_the_organisers_once_and_a_yes_or_a_final_reply_none(django_capture_on_commit_callbacks):
    space, event, staff = world("d15-attendance", capacity=1, free_on_no=True)
    member = make_member(space, "d15-att-member")
    registration = register(event, member)
    ask(event, staff, [member], django_capture_on_commit_callbacks)
    organisers = sorted([staff.pk, registrar(space).pk])  # both are Space Managers of this space
    told = NotificationEnvelope.objects.filter(makerspace=space, event="attendance_replied", audience="staff")
    attendance_confirmation.reply(registration, actor=member, answer="yes")
    assert list(told) == []  # staying is not news
    with django_capture_on_commit_callbacks(execute=True):
        reply = attendance_confirmation.reply(registration, actor=member, answer="no")
    assert reply.effect == "released"
    assert sorted(told.values_list("recipient_id", flat=True)) == organisers
    assert set(told.values_list("event", flat=True)) == {"attendance_replied"}
    with pytest.raises(ProgrammeError) as final:
        attendance_confirmation.reply(registration, actor=member, answer="no")
    assert final.value.detail["code"] == "attendance_final"
    assert sorted(told.values_list("recipient_id", flat=True)) == organisers
