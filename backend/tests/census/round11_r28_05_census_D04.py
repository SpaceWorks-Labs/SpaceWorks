"""Round 28 shard 05 (decisions 627, 760): broadcast scheduling / self-test throttles and the mentor help room alert, CX world (``cx_world``, New York space), real function bodies.

* ``programme.broadcast_schedule._confirm_locked``   a send time must be ``>= now + 5 s`` (exactly 5 s accepted, 1 us less refused); 10 campaigns queued within ``now - 1 h`` (inclusive edge) throttle
* ``programme.broadcast_test.test_self.reserve``     the 5-per-hour self-test throttle counts logs with ``created_at >= now - 1 h`` (exactly one hour ago still counts); only the lock wrapper is a double
* ``mentoring.chat_alerts.post_help_alert``          quiet hours are asked about the CLOCK instant; inside them the room post is skipped (``quiet_hours``), outside it is delivered
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from django.utils import timezone

from tests.events.admitted_setup_r41_cx11a import admitted
from tests.census.round11_r23_world_cx_census_D04 import cx_world, freeze, probes
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
HOLD = timedelta(seconds=5)


def _draft(w):
    with admitted(w.event, w.actor, command="programme.broadcast_preview.campaign_command", permission="manage_registrations", revalidate=lambda fresh: None):
        return _draft_rows(w)


def _draft_rows(w):
    from apps.events.models_broadcasts import EventBroadcast, EventBroadcastPreview
    from apps.events.programme.broadcast_preview import content_digest
    EventBroadcast.objects.filter(event=w.event, created_by=w.actor, status="draft").update(status="cancelled")  # one open draft per author (previews are append-only: never delete)
    row = EventBroadcast.objects.create(event=w.event, makerspace=w.space, created_by=w.actor, subject="Census", body="Hello {name}",
                                        statuses=["registered"], render_schema_version=2)
    preview = EventBroadcastPreview.objects.create(campaign=row, created_by=w.actor, content_sha256=content_digest(row), revision="rev", recipient_count=3)
    return row, preview


def confirm(scenario, patch):
    from rest_framework.exceptions import Throttled, ValidationError
    from apps.events.models_broadcasts import EventBroadcast
    from apps.events.programme.broadcast_schedule import _confirm_locked
    patch.setattr("apps.events.programme.broadcast_schedule.audience_proof", lambda row: (3, "rev"))
    with cx_world(scenario, patch) as w:
        at = w.end
        freeze(patch, at)
        for lead, ok in ((HOLD - EDGE, False), (HOLD, True)):
            row, preview = _draft(w)
            payload = {"confirm": True, "preview_id": preview.pk, "revision": "rev", "recipient_count": 3}
            try:
                with admitted(w.event, w.actor, command="programme.broadcast_preview.campaign_command", permission="manage_registrations", revalidate=lambda fresh: None):
                    _confirm_locked(row, w.actor, payload, available_at=at + lead, hold=False)
                accepted = True
            except ValidationError:
                accepted = False
            assert accepted is ok, (scenario.name, lead)
            assert (EventBroadcast.objects.get(pk=row.pk).status == "scheduled") is ok
        for age, throttled in ((HOUR, True), (HOUR + EDGE, False)):
            for _ in range(10):
                EventBroadcast.objects.create(event=w.event, makerspace=w.space, created_by=w.actor, subject="x", body="x", statuses=["registered"], status="sent")
            EventBroadcast.objects.filter(event=w.event).update(queued_at=at - age)
            row, preview = _draft(w)
            payload = {"confirm": True, "preview_id": preview.pk, "revision": "rev", "recipient_count": 3}
            try:
                with admitted(w.event, w.actor, command="programme.broadcast_preview.campaign_command", permission="manage_registrations", revalidate=lambda fresh: None):
                    _confirm_locked(row, w.actor, payload, available_at=None, hold=False)
                refused = False
            except Throttled:
                refused = True
            assert refused is throttled, (scenario.name, age)
            assert (row.status == "scheduled") is (not throttled) and (row.queued_at == at) is (not throttled), (scenario.name, age)


def self_test(scenario, patch):
    from rest_framework.exceptions import Throttled
    from apps.events.programme import broadcast_test
    from apps.integrations.models import EmailLog
    patch.setattr(broadcast_test, "campaign_command", lambda campaign, actor, name, payload, reserve: reserve(campaign, actor))
    patch.setattr(broadcast_test, "dispatch_email", lambda **kwargs: NS(pk=7, status="queued"))
    with cx_world(scenario, patch, plain=True) as w:
        at = w.end
        freeze(patch, at)
        w.actor.email = "staff-census@example.test"
        w.actor.email_verified_at = at - HOUR
        for age, throttled in ((HOUR, True), (HOUR + EDGE, False)):
            EmailLog.objects.filter(makerspace=w.space).delete()
            for _ in range(5):
                log = EmailLog.objects.create(makerspace=w.space, to_email="x@example.test", recipient=w.actor, subject="s", source_kind="events.broadcast_test")
                EmailLog.objects.filter(pk=log.pk).update(created_at=at - age)
            row, preview = _draft(w)
            try:
                with admitted(w.event, w.actor, command="programme.broadcast_preview.campaign_command", permission="manage_registrations", revalidate=lambda fresh: None):
                    got = broadcast_test.test_self(row, w.actor, {"preview_id": preview.pk})
                refused = False
            except Throttled:
                refused = True
            assert refused is throttled, (scenario.name, age)
            assert refused or got["state"] == "queued"


def help_alert(scenario, patch):
    from apps.events.mentoring import chat_alerts
    from apps.integrations import dispatch_destination, quiet_hours
    asked, sent = [], []
    destination = NS(pk=5, channel="telegram")
    patch.setattr(chat_alerts, "feature_enabled", lambda space, feature: True)
    patch.setattr(chat_alerts, "routes", lambda event: [NS(destination=destination)])
    patch.setattr(chat_alerts, "_already_posted", lambda intent, destination: False)
    patch.setattr(chat_alerts, "alert_text", lambda event, payload, count, drop_in=False: "help")  # 28cb7d955: room text for a drop-in
    patch.setattr(chat_alerts, "record", lambda *args, **kwargs: None)
    patch.setattr(dispatch_destination, "deliver_text_to_destination", lambda *a, **k: sent.append(k) or (True, ""))
    quiet = {}
    patch.setattr(quiet_hours, "quiet_until", lambda space, channel, at: asked.append(at) or quiet.get("until"))
    event, intent = NS(makerspace=NS(pk=1)), NS(kind="created", pk=3)
    for at in probes(scenario)[1]:
        freeze(patch, at)
        for until, posted in ((None, 1), (at + HOUR, 0)):
            del asked[:], sent[:]
            quiet["until"] = until
            assert chat_alerts.post_help_alert(intent, event, {}, [1]) == posted, (scenario.name, at, until)
            assert asked == [timezone.now()] == [at] and len(sent) == posted, (scenario.name, at)
    assert chat_alerts.post_help_alert(NS(kind="other", pk=3), event, {}, [1]) == 0 and chat_alerts.post_help_alert(intent, event, {}, []) == 0


_K = "events."
CASES = {
    key(_K + "programme.broadcast_schedule", "_confirm_locked"): confirm,
    key(_K + "programme.broadcast_test", "test_self.reserve"): self_test,
    key(_K + "mentoring.chat_alerts", "post_help_alert"): help_alert,
}
DATABASE_CASES = {k for k in CASES if "chat_alerts" not in k}
