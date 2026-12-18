import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.events.models import EventOrganizer, EventRegistration
from apps.integrations.models import NotificationDeliveryLog, NotificationDeliveryStatus, NotificationPreference
from apps.integrations.models_cutover import NotificationCutover
from apps.organizations.models import OrganizationMakerspace
from apps.tenant_rls.context import tenant_context
from apps.tenant_rls.role_contract import statement_mode
from tests.events.checkin_helpers import make_member
from tests.events.test_event_organizers import client_for, link, make_event, make_org, make_space


@pytest.mark.django_db(transaction=True)
def test_inline_organizer_room_dispatch_under_enforced_rls(probe, settings, monkeypatch):
    assert not probe.failed
    assert statement_mode(connection) == "enforce"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "canonical", "sending_enabled": True, "activated_at": timezone.now(),
    })
    venue, partner = make_space("room-notice-venue"), make_space("room-notice-partner")
    venue.enabled_modules = sorted({*venue.enabled_modules, "events"})
    venue.save(update_fields=["enabled_modules"])
    event = make_event(venue)
    org = make_org("room-notice-organizer")
    EventOrganizer.objects.create(event=event, organization=org)
    partner_link = link(org, partner)
    partner.set_telegram_bot_token("test-token")
    partner.telegram_group_chat_id = "-100999"
    partner.enabled_modules = sorted({*partner.enabled_modules, "events", "telegram"})
    partner.save()
    NotificationPreference.objects.create(makerspace=partner, feature="events", channel="telegram", enabled=True)
    monkeypatch.setattr("apps.integrations.telegram.send_message", lambda *args, **kwargs: True)

    member = make_member(venue)
    url = reverse("public-event-register", kwargs={"makerspace_slug": venue.slug, "public_token": event.public_token})
    with tenant_context(venue.pk, label="tests.organizer_room_venue"):
        assert OrganizationMakerspace.objects.filter(pk=partner_link.pk).count() == 0
        response = client_for(member).post(url, {}, format="json")
    registration = EventRegistration.objects.get(event=event, member=member)
    assert (response.status_code, response.data) == (
        201, {"registration_id": registration.pk, "status": "registered"},
    )
    with tenant_context(partner.pk, label="tests.organizer_room_partner"):
        logs = NotificationDeliveryLog.objects.filter(makerspace=partner, feature="events", channel="telegram",
                                                       event="registration_created")
        assert list(logs.values_list("status", "error", "payload__registration_id")) == [
            (NotificationDeliveryStatus.SENT, "", registration.pk),
        ]
