import pytest

from apps.data_export.classification import EXPORTED_MODELS, OMITTED_MODELS
from apps.data_export.references import RELATIONAL_USER_FIELDS
from apps.tenant_migration.tenant_dump_model_catalog import FIRST_PARTY_MODEL_RULES
from apps.tenant_migration.tenant_dump_types import ModelDisposition

pytestmark = pytest.mark.django_db


def test_history_is_classified_and_live_disclosure_controls_are_dropped():
    assert 'notifications.MemberBroadcast' in EXPORTED_MODELS
    assert ('notifications.MemberBroadcast', 'created_by') in RELATIONAL_USER_FIELDS
    for label in ('bookings.BookingCalendarFeed', 'integrations.NotificationTimingPolicy'):
        assert label in OMITTED_MODELS
        assert FIRST_PARTY_MODEL_RULES[label].disposition == ModelDisposition.DROP


def test_export_and_field_catalog_guards_cover_wp3_schema():
    from apps.data_export.guards import validate_all
    from apps.tenant_migration.tenant_dump_catalog import validate_catalog
    validate_all()
    validate_catalog()


def test_notification_delivery_and_platform_billing_state_never_resume_on_import():
    from apps.tenant_migration.tenant_dump_catalog import FIELD_POLICIES
    from apps.tenant_migration.tenant_dump_types import AuthorityDisposition

    dropped = {
        "accounts.SecurityAlert": {"attempt_id", "delivery_attempts", "delivery_retry_at", "delivery_state"},
        "accounts.User": {"optional_notice_events"},
        "managed_hosting.HostingInvoice": {"billing_contact_ids"},
        "managed_hosting.PlatformHostingBillingSettings": {"notice_templates"},
        "integrations.PlatformEmailSettings": {"operational_notices"},
        "integrations.NotificationTimingPolicy": {"event_options"},
    }
    for label, fields in dropped.items():
        for field in fields:
            assert FIELD_POLICIES[(label, field)].dispositions == (AuthorityDisposition.DROP,)
    for field in ("event_overrides", "quiet_hours"):
        assert FIELD_POLICIES[("notifications.NotificationPreference", field)].dispositions == (
            AuthorityDisposition.PRESERVE,)
