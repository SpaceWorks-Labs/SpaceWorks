"""An event place needs no phone number, and a paid place keeps why it is still empty (decision 2265)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0108_stage_activation_failures")]

    operations = [
        migrations.AlterField(model_name="eventregistration", name="phone", field=models.TextField(blank=True)),
        migrations.AddField(model_name="eventorderseat", name="buyer_seat", field=models.BooleanField(default=False)),
        migrations.AddField(
            model_name="eventorderseat", name="seating_problem",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
        migrations.AddField(
            model_name="eventorderseat", name="seating_checked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
