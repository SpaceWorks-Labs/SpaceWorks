from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("devices", "0015_command_and_shelf_replay")]

    operations = [
        migrations.AddField(
            model_name="adapterwatch", name="recording_size_bytes",
            field=models.PositiveBigIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="adapterwatch", name="recording_purge_attempted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="adapterartifact", name="purge_attempted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
