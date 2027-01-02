from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("bookings", "0032_booking_submission")]

    operations = [
        migrations.AddField(
            model_name="bookablespace", name="clone_key_fingerprint",
            field=models.CharField(blank=True, default="", editable=False, max_length=64), preserve_default=False,
        ),
        migrations.AddField(
            model_name="bookablespace", name="clone_payload_fingerprint",
            field=models.CharField(blank=True, default="", editable=False, max_length=64), preserve_default=False,
        ),
        migrations.AddConstraint(
            model_name="bookablespace",
            constraint=models.UniqueConstraint(
                fields=("makerspace", "clone_key_fingerprint"),
                condition=~models.Q(clone_key_fingerprint=""), name="bookspace_clone_replay_once",
            ),
        ),
    ]
