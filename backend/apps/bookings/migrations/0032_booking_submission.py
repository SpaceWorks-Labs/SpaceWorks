import django.core.serializers.json
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("bookings", "0031_organization_hours_bank")]

    operations = [
        migrations.CreateModel(
            name="BookingSubmission",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(max_length=64)),
                ("payload_digest", models.CharField(max_length=64)),
                ("result", models.JSONField(encoder=django.core.serializers.json.DjangoJSONEncoder)),
                ("space", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                            to="bookings.bookablespace")),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("space", "key"), name="booking_submission_space_key"),
            ]},
        ),
    ]
