from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [("operations", "0029_rollback_defaults")]

    operations = [
        migrations.AddField(
            model_name="reminderschedule",
            name="attempts",
            field=models.PositiveSmallIntegerField(db_default=0, default=0),
        ),
    ]
