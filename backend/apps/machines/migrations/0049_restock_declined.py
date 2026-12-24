"""Decision 2234: a cancelled automatic To-Buy draft stays away until the stock was restocked."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("machines", "0048_member_consumable_claim")]
    operations = [
        migrations.AddField(
            model_name="machineconsumable", name="restock_declined",
            field=models.BooleanField(default=False, editable=False)),
        migrations.AddField(
            model_name="machineconsumablepool", name="restock_declined",
            field=models.BooleanField(default=False, editable=False)),
    ]
