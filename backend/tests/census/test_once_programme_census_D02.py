"""Event form, publishing, broadcast and answer commands sent twice."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.events.models_broadcasts import EventBroadcast, EventBroadcastPreview
from apps.events.services_broadcasts import compose
from apps.integrations.models import EmailLog
from tests.encryption.conftest import enabled_encryption
from tests.events.collab_helpers import client_for
from tests.events.lane_d_helpers import fixture
from tests.events.test_broadcast_http_admission_en2 import _campaign
from tests.events.test_registration_answer_edit_v2 import _body, _edits, _values
from tests.events.test_registration_answer_edit_v2 import world as answers_world  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.events.programme.broadcast_views.BroadcastDetailView:PATCH",
    "apps.events.programme.broadcast_views.BroadcastPreviewView:POST",
    "apps.events.programme.broadcast_views.BroadcastScheduleView:POST",
    "apps.events.programme.broadcast_views.BroadcastTestView:POST",
    "apps.events.programme.broadcast_views_extra.BroadcastSendView:POST",
    "apps.events.programme.views.EventFormView:PUT",
    "apps.events.programme.views.PublishingView:PATCH",
    "apps.events.views_broadcasts.EventBroadcastActionView:POST",
    "apps.events.views_broadcasts.EventBroadcastListView:POST",
    "apps.events.views_registration_own_answers.MemberEventRegistrationAnswersView:PATCH",
)


def command(**values):
    return {"operation_id": str(uuid4()), "expected_version": 1, **values}


def assert_replays(api_call, body, changed):
    """One operation_id: the same body answers the same twice, a changed body is refused."""
    first, again = api_call(body), api_call(body)
    assert first.status_code in (200, 201), first.data
    assert again.status_code == first.status_code, again.data
    other = api_call(changed)
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")
    return first, again


def world(monkeypatch, route):
    space, actor, _member, event, _registration = fixture(monkeypatch)
    actor.email_verified_at = timezone.now()
    actor.save(update_fields=["email_verified_at"])
    campaign = _campaign(event, actor)
    api = client_for(actor)
    url = reverse(f"events-programme-admin-broadcasts-{route}", args=[event.pk, campaign.pk])
    return event, actor, campaign, api, url


def preview_of(api, event, campaign):
    url = reverse("events-programme-admin-broadcasts-preview", args=[event.pk, campaign.pk])
    answer = api.post(url, command(), format="json")
    assert answer.status_code == 200, answer.data
    return answer.data


def confirmation(preview):
    return command(preview_id=preview["preview_id"], revision=preview["revision"],
                   recipient_count=preview["recipient_count"], confirm=True)


def test_draft_save_replays_one_version_and_refuses_another_subject(monkeypatch):
    _event, _actor, campaign, api, url = world(monkeypatch, "detail")
    draft = {"subject": "New subject", "body": "Hi {{ name }}", "statuses": ["registered"], "attendance": "any",
             "design": "classic", "ctas": []}
    body = command(draft=draft)
    assert_replays(lambda values: api.patch(url, values, format="json"), body,
                   {**body, "draft": {**draft, "subject": "Another"}})
    campaign.refresh_from_db()
    assert (campaign.subject, campaign.version) == ("New subject", 2)


def test_preview_replays_one_snapshot_and_refuses_another_version(monkeypatch):
    _event, _actor, campaign, api, url = world(monkeypatch, "preview")
    body = command()
    first, again = assert_replays(lambda values: api.post(url, values, format="json"), body,
                                  {**body, "expected_version": 2})
    assert first.data["preview_id"] == again.data["preview_id"]
    assert EventBroadcastPreview.objects.filter(campaign=campaign).count() == 1


def test_self_test_replays_one_mail_and_refuses_another_preview(monkeypatch):
    event, _actor, campaign, api, url = world(monkeypatch, "test")
    body = command(preview_id=preview_of(api, event, campaign)["preview_id"])
    assert_replays(lambda values: api.post(url, values, format="json"), body,
                   {**body, "preview_id": body["preview_id"] + 1})
    assert EmailLog.objects.filter(source_kind="events.broadcast_test").count() == 1


def test_schedule_replays_one_booking_and_refuses_another_time(monkeypatch):
    event, _actor, campaign, api, url = world(monkeypatch, "schedule")
    later = timezone.now() + timedelta(hours=1)
    body = {**confirmation(preview_of(api, event, campaign)), "available_at": later.isoformat()}
    assert_replays(lambda values: api.post(url, values, format="json"), body,
                   {**body, "available_at": (later + timedelta(hours=1)).isoformat()})
    assert AuditLog.objects.filter(action="event.broadcast.scheduled").count() == 1


def test_send_replays_one_dispatch_and_refuses_another_count(monkeypatch):
    event, _actor, campaign, api, url = world(monkeypatch, "send")
    body = confirmation(preview_of(api, event, campaign))
    assert_replays(lambda values: api.post(url, values, format="json"), body,
                   {**body, "recipient_count": body["recipient_count"] + 1})
    campaign.refresh_from_db()
    assert (campaign.status, campaign.version) == ("scheduled", 2)


def test_legacy_queue_and_cancel_take_effect_once(monkeypatch):
    _space, actor, _member, event, _registration = fixture(monkeypatch)
    campaign = compose(event, actor, subject="Hello", body="Body", statuses=["registered"])
    api = client_for(actor)

    def send(route):
        return api.post(reverse(route, args=[event.pk, campaign.pk]), {}, format="json")

    first, again = send("admin-event-broadcast-queue"), send("admin-event-broadcast-queue")
    assert (first.status_code, again.status_code) == (200, 400), (first.data, again.data)
    cancelled, repeated = send("admin-event-broadcast-cancel"), send("admin-event-broadcast-cancel")
    assert (cancelled.status_code, repeated.status_code) == (200, 200), repeated.data
    assert cancelled.data["version"] == repeated.data["version"]
    assert AuditLog.objects.filter(action="event.broadcast.queued", target_id=str(campaign.pk)).count() == 1


def test_composer_create_replays_one_draft_and_refuses_another_subject(monkeypatch):
    _space, actor, _member, event, _registration = fixture(monkeypatch)
    api = client_for(actor)
    url = reverse("admin-event-broadcasts", args=[event.pk])
    body = {"subject": "A maker update", "body": "Welcome", "statuses": ["registered"], "attendance": "any",
            "render_schema_version": 2, "design": "classic", "ctas": []}
    key = str(uuid4())
    assert_replays(lambda values: api.post(url, values, format="json", HTTP_IDEMPOTENCY_KEY=key), body,
                   {**body, "subject": "Another"})
    assert EventBroadcast.objects.filter(event=event).count() == 1


def test_form_save_replays_one_revision_and_refuses_another_schema(monkeypatch):
    from tests.events.test_decision21_residual import CONDITIONAL

    _space, actor, _member, event, _registration = fixture(monkeypatch)
    api = client_for(actor)
    url = f"/api/v1/admin/events/{event.pk}/forms/registration/"
    body = command(expected_version=api.get(url).data["version"], schema=CONDITIONAL)
    first, again = assert_replays(lambda values: api.put(url, values, format="json"), body,
                                  {**body, "schema": None})
    assert first.data["version"] == again.data["version"]
    assert AuditLog.objects.filter(action="event.form_revised", target_id=str(event.pk)).count() == 1


def test_publishing_replays_one_change_and_refuses_another_listing(monkeypatch):
    _space, actor, _member, event, _registration = fixture(monkeypatch)
    api = client_for(actor)
    url = reverse("events-programme-admin-programme-publishing", kwargs={"pk": event.pk})
    body = command(expected_version=Event.objects.get(pk=event.pk).version, page_state="offline")
    assert_replays(lambda values: api.patch(url, values, format="json"), body, {**body, "page_state": "live"})
    assert AuditLog.objects.filter(action="event.publishing_changed", target_id=str(event.pk)).count() == 1


@pytest.fixture
def encrypted():
    with enabled_encryption():
        yield


def test_own_answers_sent_twice_stay_the_same_and_send_nothing(encrypted, answers_world):
    space, _event, member, row = answers_world
    url = reverse("member-event-registration-answers", args=[space.pk, row.pk])
    api, body = client_for(member), _body({"allergy": "Milk"})
    mails = EmailLog.objects.count()
    first, again = api.patch(url, body, format="json"), api.patch(url, body, format="json")
    assert (first.status_code, again.status_code) == (200, 200), again.data
    assert first.data["answers"] == again.data["answers"]
    assert _values(row) and EmailLog.objects.count() == mails
    # There is no operation key: each save is one edit and is audited as one.
    assert _edits(row) == 2
