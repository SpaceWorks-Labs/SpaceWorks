import re

from cryptography.fernet import InvalidToken
from django.db import migrations

import apps.card_designs.wallet_fields
from apps.makerspaces.secrets import PREFIX, decrypt_value, encrypt_value

_SHAPE = re.compile(r"[A-Za-z0-9_-]+")


def sealed(raw):
    """What a stored push token becomes: the envelope, or None when it can never wake a phone."""
    if _SHAPE.fullmatch(raw):
        return encrypt_value(raw)
    if raw.startswith(PREFIX):
        try:
            return raw if _SHAPE.fullmatch(decrypt_value(raw)) else None
        except (InvalidToken, ValueError):
            return None
    return None


def seal_existing(apps_registry, schema_editor):
    """Read the raw column: the model field would try to decrypt whatever an old client sent."""
    model = apps_registry.get_model("card_designs", "WalletDeviceRegistration")
    connection = schema_editor.connection
    table = connection.ops.quote_name(model._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT id, push_token FROM {table} WHERE push_token <> ''")
        for pk, raw in cursor.fetchall():
            value = sealed(raw)
            if value is None:
                cursor.execute(f"DELETE FROM {table} WHERE id = %s", [pk])
            elif value != raw:
                cursor.execute(f"UPDATE {table} SET push_token = %s WHERE id = %s", [value, pk])


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0019_wallet_push_delivery")]

    operations = [
        migrations.AlterField(
            model_name="walletdeviceregistration",
            name="push_token",
            field=apps.card_designs.wallet_fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.RunPython(seal_existing, migrations.RunPython.noop),
    ]
