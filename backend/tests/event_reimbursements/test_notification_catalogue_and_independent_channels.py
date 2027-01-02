import pytest
from apps.integrations.models import NotificationPreference
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_catalog import FEATURE_EVENTS
from apps.integrations.notification_catalog_money import REIMBURSEMENT_EVENTS, template_key
from apps.integrations.email_templates_registry import get_entry
from apps.integrations.notification_resolution import resolve
from apps.integrations.messaging.projections import PROJECTION_KEYS
from .helpers import requested

pytestmark = pytest.mark.django_db(transaction=True)


def test_private_email_survives_inbox_off_and_domain_off_refuses(world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space = world.space
    space.enabled_modules += ["email"]
    space.save(update_fields=["enabled_modules"])
    NotificationPreference.objects.create(makerspace=space, feature="events", channel="email", enabled=True)
    row = requested(world)
    envelope = NotificationEnvelope.objects.get(source_kind="event.reimbursement", event="reimbursement.requested")
    assert envelope.recipient_id == world.owner.pk
    assert [target.channel for target in resolve(envelope)] == ["email"]
    space.enabled_modules.remove("event_reimbursements")
    space.save(update_fields=["enabled_modules"])
    assert resolve(envelope) == []
    space.enabled_modules.append("event_reimbursements")
    space.save(update_fields=["enabled_modules"])
    assert [target.channel for target in resolve(envelope)] == ["email"]
    assert str(row.pk) == envelope.source_id


def test_every_reimbursement_event_has_private_editor_and_safe_projection():
    for event in REIMBURSEMENT_EVENTS:
        staff = event in {"reimbursement.queue", "reimbursement.claim_submitted", "reimbursement.claim_appealed"}
        assert event in FEATURE_EVENTS["events"]
        entry = get_entry("events", "staff" if staff else "requester", template_key(event))
        assert entry is not None
        assert {field["name"] for field in entry.fields} == {"makerspace.name"}
        assert PROJECTION_KEYS[("events", event, "staff" if staff else "member")] == ("makerspace.name",)
