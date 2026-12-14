from django.core.validators import MinValueValidator
from django.db import migrations, models

from apps.payments.money_model import MoneyDecimalField


class Migration(migrations.Migration):
    dependencies = [("machines", "0045_job_submission_idempotency")]

    operations = [
        migrations.AddField(
            model_name="machineusageentry",
            name="price",
            field=MoneyDecimalField(
                max_digits=13, decimal_places=3, null=True, blank=True,
                validators=[MinValueValidator(0)],
            ),
        ),
        migrations.AddConstraint(
            model_name="machineusageentry",
            constraint=models.CheckConstraint(
                condition=models.Q(price__gte=0), name="machineusage_price_nonnegative",
            ),
        ),
    ]
