from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("machines", "0047_machine_required_quiz")]

    operations = [
        migrations.AlterField(
            model_name="servicerequestconsumableusage",
            name="phase",
            field=models.CharField(
                choices=[("estimate", "Estimate"), ("actual", "Actual"), ("claim", "Member report")], max_length=8),
        ),
    ]
