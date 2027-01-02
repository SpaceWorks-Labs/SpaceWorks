"""persona-fx-setup F11 (decision 2151): the operator's imprint, beside privacy and terms."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0065_notification_written_for")]

    operations = [
        migrations.AlterField(
            model_name="platformlegalpage", name="slug",
            field=models.CharField(choices=[("privacy", "Privacy"), ("terms", "Terms"), ("imprint", "Imprint")], max_length=16),
        ),
    ]
