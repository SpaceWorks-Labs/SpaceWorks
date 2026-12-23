from django.db import migrations

import apps.card_designs.wallet_fields


def encrypt_existing(apps_registry, schema_editor):
    model = apps_registry.get_model("card_designs", "WalletDeviceRegistration")
    for row in model.objects.using(schema_editor.connection.alias).exclude(push_token="").iterator():
        row.save(update_fields=["push_token"])  # reading keeps the plain text; saving seals it


class Migration(migrations.Migration):
    dependencies = [("card_designs", "0019_wallet_push_delivery")]

    operations = [
        migrations.AlterField(
            model_name="walletdeviceregistration",
            name="push_token",
            field=apps.card_designs.wallet_fields.EncryptedTextField(blank=True, default=""),
        ),
        migrations.RunPython(encrypt_existing, migrations.RunPython.noop),
    ]
