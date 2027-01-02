from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("managed_hosting", "0008_applications_open")]

    operations = [
        migrations.AddField(model_name="hostinginvoice", name="unclosed_pages",
                            field=models.JSONField(blank=True, default=list)),
    ]
