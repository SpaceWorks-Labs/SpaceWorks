"""Decision 2242: a notice may belong to one member unit; every existing notice stays a whole-space notice."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notifications", "0015_space_notice_board"),
        ("makerspaces", "0146_member_units"),
    ]

    operations = [
        migrations.AddField(
            model_name="spacenotice",
            name="unit",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE,
                                    related_name="+", to="makerspaces.memberunit"),
        ),
    ]
