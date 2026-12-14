from importlib import import_module

import django.db.models.deletion
from django.db import migrations, models


OLD_GUARD = import_module("apps.payments.migrations.0020_billing_due_refund_amendments").GUARD_SQL.split(
    "CREATE FUNCTION payments_due_date_guard", 1
)[0]
GUARD = OLD_GUARD.replace(
    "NEW.amends_id IS DISTINCT FROM OLD.amends_id",
    "NEW.amends_id IS DISTINCT FROM OLD.amends_id OR "
    "NEW.capture_payment_key IS DISTINCT FROM OLD.capture_payment_key",
).replace(
    "AND (NEW.amends_id IS NULL",
    "AND r.capture_payment_key = '' AND (NEW.amends_id IS NULL",
)


def mark_capture_cases(apps, schema_editor):
    cases = apps.get_model("payments", "RefundCase")
    flags = apps.get_model("payments", "PaymentCaptureFlag")
    cases.objects.using(schema_editor.connection.alias).filter(
        reason_code="capture_flagged",
        pk__in=flags.objects.using(schema_editor.connection.alias).filter(
            kind__in=("late", "duplicate"), captured_amount__isnull=False,
        ).exclude(provider_payment_id="").values("refund_case_id"),
    ).update(separate_capture=True)


class Migration(migrations.Migration):
    dependencies = [("payments", "0052_dues_per_activation")]

    operations = [
        migrations.AddField(
            "refund", "capture_payment_key", models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField("refundcase", "separate_capture", models.BooleanField(default=False)),
        migrations.AlterField(
            "paymentcaptureflag", "refund_case",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                              related_name="capture_flags", to="payments.refundcase"),
        ),
        migrations.RunPython(mark_capture_cases, migrations.RunPython.noop),
        migrations.RemoveConstraint("refundcase", "refund_case_one_active_per_payment"),
        migrations.AddConstraint(
            "refundcase", models.UniqueConstraint(
                fields=["payment"], condition=models.Q(status__in=["open", "approval_failed"], separate_capture=False),
                name="refund_case_one_active_per_payment",
            ),
        ),
        migrations.AddConstraint(
            "refund", models.CheckConstraint(
                condition=~models.Q(provider="manual") | models.Q(capture_payment_key=""),
                name="refund_capture_online_only",
            ),
        ),
        migrations.AddIndex(
            "refund", models.Index(fields=["provider", "capture_payment_key"],
                                   condition=~models.Q(capture_payment_key=""), name="refund_capture_key_idx"),
        ),
        migrations.RunSQL(GUARD, OLD_GUARD),
    ]
