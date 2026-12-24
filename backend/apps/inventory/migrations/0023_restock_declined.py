"""Decision 2234: a cancelled automatic To-Buy draft stays away until the stock was restocked."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0022_money_three_decimals")]
    operations = [
        migrations.AddField(
            model_name="inventoryproduct", name="restock_declined",
            field=models.BooleanField(default=False, editable=False)),
    ]
