"""FEAT-GROUPINGS seam: an optional smart group that limits which members a plan renews automatically."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("groupings", "0001_initial"),
        ("makerspaces", "0159_plan_payment_mode_renewal_conditions"),
    ]

    operations = [
        migrations.AddField("membershipplan", "renewal_smart_group", models.ForeignKey(
            blank=True, default=None, null=True, on_delete=django.db.models.deletion.SET_NULL,
            related_name="+", to="groupings.smartgroup")),
    ]
