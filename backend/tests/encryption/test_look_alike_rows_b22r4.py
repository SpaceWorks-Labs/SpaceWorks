"""backend-B22 r4: look-alike text in real rows, encryption off, then on, then rolled back.

Needs PostgreSQL 16.
"""
import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import override_settings

from apps.encryption.look_alike_rows import settle_before_encryption
from apps.encryption.look_alikes import ReservedText
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.readiness import assert_ready
from apps.encryption.services import get_or_create_active_dek
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import Makerspace
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)

CRAFTED = "pii:gcm:v1:1:AAAAAAAAAAAAAAAA:AAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def _request(text):
    """A row from before the rule existed: the text is written past the model."""
    space = Makerspace.objects.create(name="Old Text", slug="old-text")
    person = get_user_model().objects.create_user(username="old-text-person")
    row = HardwareRequest.objects.create(
        makerspace=space, requester=person, requester_username="old-text-person", requester_name="before",
        requester_contact_email="old@example.test", requester_contact_phone="1", requested_for="drill")
    HardwareRequest._base_manager.filter(pk=row.pk).update(requester_name=text)
    return space, row.pk


def _stored(pk):
    with connection.cursor() as cursor:
        cursor.execute("SELECT requester_name FROM hardware_requests_hardwarerequest WHERE id = %s", [pk])
        return cursor.fetchone()[0]


@pytest.mark.parametrize("text", ["pii:gcm:v1:1:hello", CRAFTED])
def test_old_text_reads_as_text_and_is_encrypted_when_encryption_is_turned_on(text):
    space, pk = _request(text)
    row = HardwareRequest.objects.get(pk=pk)
    assert row.requester_name == text
    row.save()
    with pytest.raises(ReservedText):
        HardwareRequest.objects.filter(pk=pk).update(requester_name=text)
    with enabled_encryption():
        assert_ready()
        assert HardwareRequest.objects.get(pk=pk).requester_name == text
        call_command("backfill_scoped_pii", makerspace=space.pk, model="hardware_requests.HardwareRequest")
        assert _stored(pk) != text and HardwareRequest.objects.get(pk=pk).requester_name == text
        key = MakerspaceEncryptionKey.objects.get(makerspace=space)
        assert key.version == 2  # the number the text names stays without a key
        assert_ready()


def test_binding_the_search_key_settles_text_that_names_a_key_the_space_already_has():
    space, pk = _request("before")
    with enabled_encryption():
        assert get_or_create_active_dek(space.pk).key.version == 1
        real = HardwareRequest.objects.get(pk=pk)
        real.requester_username = "kept"
        real.save()
        HardwareRequest._base_manager.filter(pk=pk).update(requester_name=CRAFTED)
        assert settle_before_encryption() == (1, [])
        row = HardwareRequest.objects.get(pk=pk)
        assert row.requester_name == f" {CRAFTED}" and row.requester_username == "kept"
        with override_settings(PII_ENCRYPTION_ENABLED=False):
            assert HardwareRequest.objects.get(pk=pk).requester_username == "kept"
