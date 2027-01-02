"""Encrypt integration secrets written by the old makerspace creation path."""

from functools import reduce
from operator import or_

from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError
from django.db.models import Q

PREFIX = "fernet:"
FIELDS = ("telegram_bot_token", "smtp_password", "slack_webhook_url", "mattermost_webhook_url", "discord_webhook_url")


def backfill(apps, schema_editor):
    from apps.apiclients.crypto import encrypt_secret

    # No row lock: the AlterFields above hold the whole table exclusively until this migration commits.
    spaces = apps.get_model("makerspaces", "Makerspace").objects.using(schema_editor.connection.alias)
    plaintext = reduce(or_, (~Q(**{field: ""}) & ~Q(**{f"{field}__startswith": PREFIX}) for field in FIELDS))
    for space in spaces.filter(plaintext).only("pk", *FIELDS).order_by("pk").iterator(chunk_size=200):
        changed = {}
        for field in FIELDS:
            value = getattr(space, field)
            if value and not value.startswith(PREFIX):
                changed[field] = PREFIX + encrypt_secret(value).decode()
        if changed:
            spaces.filter(pk=space.pk).update(**changed)


def refuse_reverse(apps, schema_editor):
    # Irreversible on purpose (line-operations-03-r2, R2-1): the encrypted values are not decrypted back, and
    # shrinking the two columns to 200 characters would fail (or need truncation) once a ciphertext is longer.
    raise IrreversibleError("makerspaces 0170 cannot be reversed: integration secrets stay encrypted in 1200-character columns.")


class Migration(migrations.Migration):
    dependencies = [("makerspaces", "0169_backfill_renewal_credit")]
    operations = [
        # Legacy plaintext could fill either 200-character column with Unicode.
        migrations.AlterField("makerspace", "telegram_bot_token", models.CharField(max_length=1200, blank=True)),
        migrations.AlterField("makerspace", "smtp_password", models.CharField(max_length=1200, blank=True)),
        migrations.RunPython(backfill, refuse_reverse),  # runs first on reverse, so the AlterFields never shrink
    ]
