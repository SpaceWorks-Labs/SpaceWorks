from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("boxes", "0013_qrcode_external_source")]

    operations = [
        migrations.AddField(
            model_name=model_name,
            name="capture_source",
            field=models.CharField(
                max_length=8, choices=[("camera", "Camera"), ("manual", "Manual"), ("list", "List")],
                blank=True, default="",
            ),
        )
        for model_name in ("boxscan", "qrscanevent")
    ]
