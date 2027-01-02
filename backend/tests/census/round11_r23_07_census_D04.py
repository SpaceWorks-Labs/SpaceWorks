"""Round 23 shard 07 (decisions 627, 760): attendance confirmation and event broadcasts on the CX world (``round11_r23_world_cx.cx_world``), New York space, real commands.

* ``attendance_confirmation.send``    refused ``event_closed`` once ``now >= event.ends_at``; a second send within 12 ELAPSED hours of the last round is ``attendance_too_soon``
                                      (strict ``<``: exactly 12 h later is allowed)
* ``attendance_confirmation.reply``   an answer is refused ``event_closed`` at ``now >= event.ends_at``
* ``broadcasts.authorize``            a queued campaign is not due while ``available_at > now`` (``PermissionDenied``); at the instant it is due
* ``services_broadcasts.change_admitted``  ``queue`` is throttled at 10 campaigns queued within the last hour (``queued_at >= now - 1 h``: exactly one hour ago still counts)
"""
from datetime import timedelta

from tests.census.round11_r23_world_cx_census_D04 import DAY, EDGE, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)


def _code(error):
    return getattr(error, "detail", {}).get("code") if isinstance(getattr(error, "detail", None), dict) else None


def send(scenario, patch):
    from apps.events.attendance_confirmation import send as command
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.models import Event
    from apps.events.models_participation import EventAttendanceRound
    with cx_world(scenario, patch) as w:
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)
        w.event.refresh_from_db()
        for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
            EventAttendanceRound.objects.filter(event=w.event).delete()
            freeze(patch, at)
            try:
                command(w.event, actor=w.actor, kind="confirmation")
                refused = False
            except ProgrammeError as error:
                assert _code(error) == "event_closed", (scenario.name, at, error.detail)
                refused = True
            assert refused is closed, (scenario.name, at)
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end + 30 * DAY)
        w.event.refresh_from_db()
        at = w.end
        freeze(patch, at)
        for age, too_soon in ((12 * HOUR - EDGE, True), (12 * HOUR, False)):
            EventAttendanceRound.objects.filter(event=w.event).delete()
            first = command(w.event, actor=w.actor, kind="confirmation")
            EventAttendanceRound.objects.filter(pk=first.pk).update(created_at=at - age)
            try:
                command(w.event, actor=w.actor, kind="confirmation")
                refused = False
            except ProgrammeError as error:
                assert _code(error) == "attendance_too_soon", (scenario.name, age, error.detail)
                refused = True
            assert refused is too_soon, (scenario.name, age)


def reply(scenario, patch):
    from apps.events.attendance_confirmation import reply as command
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.models import Event, EventRegistration
    from apps.events.models_participation import EventAttendanceReply
    with cx_world(scenario, patch) as w:
        Event.objects.filter(pk=w.event.pk).update(ends_at=w.end)
        registration = EventRegistration.objects.get(pk=w.rows["registration"].pk)
        member = registration.member
        for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
            EventAttendanceReply.objects.filter(registration=registration).delete()
            EventAttendanceReply.objects.create(makerspace=w.space, event=w.event, registration=registration, asked_at=at - DAY)
            registration = EventRegistration.objects.get(pk=registration.pk)
            freeze(patch, at)
            try:
                row = command(registration, actor=member, answer=EventAttendanceReply.Answer.YES)
                refused = False
            except ProgrammeError as error:
                assert _code(error) == "event_closed", (scenario.name, at, error.detail)
                refused = True
            assert refused is closed, (scenario.name, at)
            if not refused:
                assert (row.answer, row.replied_at) == ("yes", at), (scenario.name, at)


def _legacy_campaign(w, **values):
    from apps.events.models_broadcasts import EventBroadcast
    return EventBroadcast.objects.create(event=w.event, makerspace=w.space, created_by=w.actor, subject="Census", body="Hello {name}",
                                         statuses=["registered"], **values)


def authorize(scenario, patch):
    from django.core.exceptions import PermissionDenied
    from rest_framework.exceptions import PermissionDenied as ApiDenied
    from apps.events.services_broadcasts import change
    with cx_world(scenario, patch) as w:
        for at, denied in zip(probes(scenario)[1], (True, False, False), strict=True):
            campaign = _legacy_campaign(w, status="queued", available_at=w.end)
            freeze(patch, at)
            try:
                got = change(campaign, w.actor, "cancel")
                refused = False
            except (PermissionDenied, ApiDenied):
                refused = True
            assert refused is denied, (scenario.name, at)
            campaign.refresh_from_db()
            assert campaign.status == ("queued" if denied else "cancelled"), (scenario.name, at, campaign.status)
            assert denied or got.completed_at == at, (scenario.name, at)


def change_admitted(scenario, patch):
    from rest_framework.exceptions import Throttled
    from apps.events.services_broadcasts import change
    with cx_world(scenario, patch) as w:
        at = w.end
        freeze(patch, at)
        for age, throttled in ((HOUR, True), (HOUR + EDGE, False)):
            for _ in range(10):
                _legacy_campaign(w, status="sent", queued_at=at - age)
            from apps.events.models_broadcasts import EventBroadcast
            EventBroadcast.objects.filter(event=w.event, status="sent").update(queued_at=at - age)
            campaign = _legacy_campaign(w)
            try:
                got = change(campaign, w.actor, "queue")
                refused = False
            except Throttled:
                refused = True
            assert refused is throttled, (scenario.name, age)
            campaign.refresh_from_db()
            assert campaign.status == ("draft" if throttled else "queued"), (scenario.name, age, campaign.status)
            assert throttled or got.queued_at == at, (scenario.name, age)
            EventBroadcast.objects.filter(event=w.event).delete()


CASES = {
    key("events.attendance_confirmation", "send"): send,
    key("events.attendance_confirmation", "reply"): reply,
    key("events.broadcasts", "authorize"): authorize,
    key("events.services_broadcasts", "change_admitted"): change_admitted,
}
DATABASE_CASES = set(CASES)
