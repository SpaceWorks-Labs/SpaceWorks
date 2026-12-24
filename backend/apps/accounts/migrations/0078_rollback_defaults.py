from django.db import migrations, models


class Migration(migrations.Migration):
    """Code from before an added column must still be able to insert after a failed update goes back."""

    dependencies = [("accounts", "0077_walk_in_address_is_a_contact")]

    operations = [
        migrations.AlterField("usermfa", "failed_attempts", models.PositiveSmallIntegerField(db_default=0, default=0)),
    ]
