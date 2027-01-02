from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("procurement", "0012_cost_currencies")]

    operations = [
        migrations.AddField(
            model_name="tobuyreceipt", name="size_bytes",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
    ]
