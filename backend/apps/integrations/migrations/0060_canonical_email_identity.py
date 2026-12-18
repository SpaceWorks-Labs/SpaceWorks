"""One reserved mail log for the immutable canonical delivery identity."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("integrations", "0059_operational_notice_settings")]
    operations = [migrations.AddConstraint(model_name="emaillog",
        constraint=models.UniqueConstraint(models.F("source_metadata__delivery_id"),
            condition=models.Q(source_kind="notification.envelope", source_metadata__has_key="delivery_id"),
            name="uniq_canonical_email_delivery"))]
