from django.db import migrations, models


def freeze_current_currency(apps, schema_editor):
    """Quotes made before this column were made in the currency the space has now."""
    Registration = apps.get_model("events", "EventRegistration")
    Settings = apps.get_model("payments", "MakerspacePaymentSettings")
    default = Settings._meta.get_field("default_currency").get_default()
    quoted = Registration.objects.filter(quoted_amount__gt=0, quoted_currency="")
    for space_id in list(quoted.values_list("event__makerspace_id", flat=True).distinct()):
        currency = Settings.objects.filter(makerspace_id=space_id).values_list("default_currency", flat=True).first()
        quoted.filter(event__makerspace_id=space_id).update(quoted_currency=currency or default)


class Migration(migrations.Migration):

    dependencies = [("events", "0110_speaker_check_in_upgrade"), ("payments", "0063_provider_refund_reversal")]

    operations = [
        migrations.AddField(
            model_name="eventregistration",
            name="quoted_currency",
            field=models.CharField(blank=True, default="", max_length=3),
        ),
        migrations.RunPython(freeze_current_currency, migrations.RunPython.noop),
    ]
