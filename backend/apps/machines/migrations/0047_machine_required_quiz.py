from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("forms_quiz", "0002_attempt_operation"),
        ("machines", "0046_machine_usage_price"),
    ]

    operations = [
        migrations.AddField(
            model_name="machine",
            name="required_quiz",
            field=models.ForeignKey(
                "forms_quiz.Quiz", blank=True, editable=False, null=True, on_delete=models.RESTRICT, related_name="+",
            ),
        ),
    ]
