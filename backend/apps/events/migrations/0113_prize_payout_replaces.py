"""Decision 2336: a prize paid again after its money came back names the payout it replaces."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("events", "0112_stage_form_published_apart")]

    operations = [
        migrations.AddField(
            model_name="hackathonprizepayout", name="replaces",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="+", to="events.hackathonprizepayout")),
    ]
