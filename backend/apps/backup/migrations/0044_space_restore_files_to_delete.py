from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("backup", "0043_space_restore_member_guards")]

    operations = [
        migrations.AddField(
            model_name="makerspacerestoreoperation",
            name="files_to_delete",
            field=models.JSONField(blank=True, default=list, editable=False),
        ),
    ]
