"""persona-fx-public F7: the space's own accessibility notes, shown on public pages."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("makerspaces", "0173_loan_policy_overdue_block")]

    operations = [
        migrations.AddField(
            model_name="makerspace",
            name="accessibility_notes",
            field=models.TextField(blank=True, default="", max_length=1000),
        ),
    ]
