from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("forms_quiz", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="quizattempt", name="operation_id", field=models.UUIDField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name="quizattempt", name="operation_digest",
            field=models.CharField(blank=True, default="", editable=False, max_length=64),
        ),
        migrations.AddConstraint(
            model_name="quizattempt",
            constraint=models.UniqueConstraint(
                fields=("quiz", "membership", "operation_id"), name="uniq_quiz_attempt_operation",
            ),
        ),
    ]
