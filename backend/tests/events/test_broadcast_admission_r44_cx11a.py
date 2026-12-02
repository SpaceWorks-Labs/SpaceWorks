"""Legacy broadcast services enter the same source boundary as the composer."""
import pytest
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.encryption.events_admission import EventsAdmissionRequired, strict_scope
from apps.events.models_broadcasts import EventBroadcast
from apps.events.services_broadcasts import compose, change
from tests.events.lane_d_helpers import fixture
from tests.encryption.conftest import enabled_encryption
from tests.modules.test_switch_matrix_objects_ev_support import disable
from tests.modules.switch_gap_helpers_cx11a import restore

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("encrypted", [False, True])
def test_legacy_campaign_create_and_cancel_need_live_admission_and_keep_private_copy(monkeypatch, encrypted):
    space, actor, _, event, _ = fixture(monkeypatch)
    with enabled_encryption() if encrypted else override_settings(PII_ENCRYPTION_ENABLED=False):
        campaign = compose(event, actor, subject="Private subject", body="Private body", statuses=["registered"])
        assert (campaign.event_id, campaign.subject, campaign.body, campaign.status) == (
            event.pk, "Private subject", "Private body", "draft")
        assert AuditLog.objects.filter(makerspace=space, action="event.broadcast.created", target_id=str(campaign.pk)).count() == 1
        with strict_scope(event.pk, fresh=True), pytest.raises(EventsAdmissionRequired) as caught:
            _ = campaign.body
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
        change(campaign, actor, "cancel")
        campaign.refresh_from_db()
        assert (campaign.status, campaign.version, campaign.body) == ("cancelled", 2, "Private body")
        assert AuditLog.objects.filter(makerspace=space, action="event.broadcast.cancelled", target_id=str(campaign.pk)).count() == 1


@pytest.mark.parametrize("key", ["events", "events.broadcasts", "email", "notifications"])
def test_legacy_compose_refuses_disabled_source_before_preparation_then_restores(key, monkeypatch):
    space, actor, _, event, _ = fixture(monkeypatch)
    field, saved = disable(space, key)
    before = (EventBroadcast.objects.count(), AuditLog.objects.count())
    with monkeypatch.context() as blocked:
        blocked.setattr("apps.encryption.preparation.prepare_tenants",
            lambda *a, **kw: pytest.fail("disabled broadcast prepared keys"))
        from apps.makerspaces.guards import SurfaceOff
        with pytest.raises(SurfaceOff) as caught:
            compose(event, actor, subject="Private subject", body="Private body", statuses=["registered"])
        assert caught.value.status_code == 404
        assert str(caught.value.detail["code"]) == ("feature_disabled" if "." in key else "module_disabled")
    assert (EventBroadcast.objects.count(), AuditLog.objects.count()) == before
    restore(space, field, saved)
    campaign = compose(event, actor, subject="Private subject", body="Private body", statuses=["registered"])
    assert (campaign.status, campaign.subject, EventBroadcast.objects.count()) == ("draft", "Private subject", before[0] + 1)
