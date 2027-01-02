from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    """An address typed on a walk-in no longer counts as an account's address. The rule only gets narrower, so
    every stored row still fits it."""

    dependencies = [("accounts", "0076_end_manager_passwords")]

    operations = [
        migrations.RemoveConstraint("user", "uniq_person_email"),
        migrations.AddConstraint("user", models.UniqueConstraint(
            Lower("email"),
            condition=models.Q(("account_kind", "member"), ("is_walk_in", False), models.Q(("email", ""), _negated=True)),
            name="uniq_person_email")),
    ]
