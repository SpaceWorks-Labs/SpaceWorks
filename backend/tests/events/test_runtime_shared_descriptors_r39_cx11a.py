"""Events-only enforcement on account PII and tenant credential descriptors."""
import pytest

from apps.accounts.models_staff_invitations import StaffInvitation
from apps.encryption.events_admission import EventsAdmissionRequired, strict_scope
from apps.makerspaces.models import Makerspace
from tests.events.test_runtime_fence_r39_cx11a import grant

pytestmark = pytest.mark.area_events


@pytest.mark.parametrize("getter,expected", [
    (lambda: StaffInvitation(makerspace_id=7, account_id=23, email_ciphertext="private").email, "private"),
    (lambda: Makerspace(pk=7, telegram_bot_token="private").get_telegram_bot_token(), "private"),
    (lambda: Makerspace(pk=7, smtp_password="private").get_smtp_password(), "private"),
    (lambda: Makerspace(pk=7, slack_webhook_url="private").get_slack_webhook_url(), "private"),
    (lambda: Makerspace(pk=7, mattermost_webhook_url="private").get_mattermost_webhook_url(), "private"),
    (lambda: Makerspace(pk=7, discord_webhook_url="private").get_discord_webhook_url(), "private"),
    (lambda: Makerspace(pk=7, email_provider_config='{"key":"private"}').get_email_provider_config(), {"key": "private"}),
])
def test_shared_descriptors_keep_non_events_behavior_and_require_matching_grant(getter, expected):
    assert getter() == expected
    with strict_scope():
        with pytest.raises(EventsAdmissionRequired) as missing:
            getter()
        assert (missing.value.status_code, missing.value.code) == (500, "events_admission_required")
        grant(tenant=8)
        with pytest.raises(EventsAdmissionRequired) as mismatch:
            getter()
        assert (mismatch.value.status_code, mismatch.value.code) == (500, "events_admission_required")
        grant()
        assert getter() == expected
    assert getter() == expected


def test_account_descriptor_checks_the_bound_person():
    row = StaffInvitation(makerspace_id=7, account_id=24, email_ciphertext="private")
    with strict_scope():
        grant(account=23)
        with pytest.raises(EventsAdmissionRequired) as caught:
            row.email
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
    assert row.email == "private"


def test_new_undeclared_service_helper_is_scoped_automatically(monkeypatch):
    from apps.events import runtime_registry, services_preflight
    from apps.events.models_orders import EventOrderSeat
    def unreviewed_private_entry(row):
        return row.attendee_email
    unreviewed_private_entry.__module__ = services_preflight.__name__
    key = "apps.events.services_preflight.unreviewed_private_entry"
    row = EventOrderSeat(pk=1, makerspace_id=7, event_id=11, attendee_email="private")
    with monkeypatch.context() as scoped:
        scoped.setattr(services_preflight, "unreviewed_private_entry", unreviewed_private_entry, raising=False)
        scoped.setitem(runtime_registry.ENTRIES, key, None)
        runtime_registry._services({})
        assert runtime_registry.ENTRIES[key] is services_preflight.unreviewed_private_entry
        with pytest.raises(EventsAdmissionRequired) as caught:
            services_preflight.unreviewed_private_entry(row)
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
    assert row.attendee_email == "private"


# transaction=True: inside the default test transaction the document mixin takes its in-atomic branch
# (its own key custody), not the shared mapper path whose key loader this test substitutes.
@pytest.mark.django_db(transaction=True)
def test_prepared_new_model_ciphertext_checks_actual_row_and_its_bound_event(settings, monkeypatch):
    from apps.encryption import mappers
    from apps.encryption.crypto import encrypt
    from apps.events.models_event import Event
    from apps.events.models_registration import EventRegistration
    settings.PII_ENCRYPTION_ENABLED = True
    key = b"a" * 32
    envelope = encrypt(b"private", key, key_version=1, makerspace_id=7,
        table=EventRegistration._meta.db_table, pk=19, field="name")
    calls = []
    monkeypatch.setattr(mappers, "get_dek", lambda tenant, version, **kwargs: calls.append((tenant, version)) or key)
    row = EventRegistration(pk=19, event=Event(pk=11, makerspace_id=7), name=envelope)
    assert row.name == "private"
    row.__dict__.pop("_pii_plain_values")
    with strict_scope():
        grant()
        assert row.name == "private"
    assert calls == [(7, 1), (7, 1)]
    assert row.name == "private"
