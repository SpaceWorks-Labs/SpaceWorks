"""Production-shaped cold tenants for the pass-18 preparation regressions."""
import pytest
from cryptography.fernet import Fernet
from django.utils import timezone

from apps.encryption.cache import dek_cache
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events.credentials import preparation as credentials
from apps.events.submissions import pii
from tests.accounts.account_factories import make_staff
from tests.encryption.conftest import enabled_encryption
from tests.events.checkin_helpers import make_event, make_member, register
from tests.events.test_submission_preparation_order_r15_cx11a import block_preparation, no_custody
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_helpers import live_space
from tests.modules.switch_matrix_object_helpers import client_for


@pytest.fixture(params=[False, True], ids=["no-key", "encrypted-cold-cache"])
def cold_event_world(request, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "pass-18-independent-station-pepper"
    space = live_space("preparation-r18", {"events", "membership", "member_accounts"}, features=[
        "events.account_registration", "events.website", "events.offline_checkin",
        "events.short_links", "events.orders", "events.transfers",
        # events.orders requires events.ticket_types; without it the declared orders and
        # transfers capabilities were never effective (found by fix pass 40).
        "events.ticket_types",
    ])
    actor = make_staff(space, username="preflight-manager", access_status="active")
    owner, recipient = make_member(space, username="owner"), make_member(space, username="recipient")
    recipient.email_verified_at = timezone.now()
    recipient.save(update_fields=["email_verified_at"])
    event = make_event(space)
    registration = register(event, owner)
    staff_clients = {native: client_for(actor, space, native) for native in (False, True)}
    recipients = {native: member_client(recipient, native) for native in (False, True)}
    with enabled_encryption():
        if request.param:
            with pii.prepare_documents(event.pk):
                registration.email = owner.email
                registration.save(update_fields=["email"])
            raw = type(registration).objects.filter(pk=registration.pk).values_list("email", flat=True).get()
            assert is_envelope(raw)
        assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == int(request.param)
        dek_cache.clear()
        no_custody(space)
        yield space, event, actor, registration, recipient, staff_clients, recipients
        no_custody(space)
        dek_cache.clear()


def block_all_preparation(monkeypatch):
    dek_cache.clear()
    calls = block_preparation(monkeypatch)

    def forbidden(*args, **kwargs):
        calls.append("credentials")
        raise AssertionError("Refused command must not prepare credentials")

    monkeypatch.setattr(credentials, "prepare_event_credentials", forbidden)
    return calls
