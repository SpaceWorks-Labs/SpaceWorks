from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0103_help_action_assignees")]

    operations = [
        migrations.AddConstraint(
            model_name="eventorder",
            constraint=models.UniqueConstraint(
                fields=("series", "buyer"),
                condition=models.Q(kind="pass", status="pending"),
                name="event_one_pending_series_pass",
            ),
        ),
    ]
