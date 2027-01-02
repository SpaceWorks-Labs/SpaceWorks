"""backend-B17 r2 F3: an odd stored token never stops the upgrade."""
import importlib
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection

from apps.card_designs.models import WalletDeviceRegistration, WalletPass
from apps.makerspaces.secrets import encrypt_value

migration = importlib.import_module("apps.card_designs.migrations.0020_encrypt_wallet_push_tokens")


@pytest.fixture
def key(settings):
    from cryptography.fernet import Fernet
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()


def test_each_stored_value_is_sealed_kept_or_dropped(key):
    already = encrypt_value("def456")
    assert migration.sealed(already) == already
    assert migration.sealed("abc123").startswith("fernet:")
    assert migration.sealed("fernet:junk") is None
    assert migration.sealed("not a token") is None


def test_a_damaged_value_reads_as_empty_instead_of_raising(key):
    field = WalletDeviceRegistration._meta.get_field("push_token")
    assert field.from_db_value("fernet:junk", None, None) == ""


@pytest.mark.django_db
def test_the_upgrade_step_survives_junk_and_can_run_twice(key):
    from tests.l3_local.helpers import card_space, manager, member
    from apps.makerspaces import member_card_services as cards

    space = card_space("b17-token-migration")
    card = cards.issue_card(manager(space), member(space)[1])
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform="apple", serial="m20")
    for name, raw in (("clear", "abc123"), ("junk", "fernet:junk"), ("sealed", encrypt_value("def456"))):
        device = WalletDeviceRegistration.objects.create(wallet_pass=row, device_digest=name)
        with connection.cursor() as cursor:
            cursor.execute("UPDATE card_designs_walletdeviceregistration SET push_token = %s WHERE id = %s",
                           [raw, device.pk])
    for _ in range(2):
        migration.seal_existing(apps, SimpleNamespace(connection=connection))
    assert dict(row.devices.values_list("device_digest", "push_token")) == {"clear": "abc123", "sealed": "def456"}
