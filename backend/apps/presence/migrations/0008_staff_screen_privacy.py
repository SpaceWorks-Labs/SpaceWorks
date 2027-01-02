from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("presence", "0007_display_provision_replay")]

    operations = [
        migrations.AddField("presencepreference", "hidden_from_screens", models.BooleanField(default=False)),
    ]
