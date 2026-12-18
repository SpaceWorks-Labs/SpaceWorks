from django.db import migrations
from django.db.models import F, Q


def recover_legacy_refunds(apps, schema_editor):
    refund = apps.get_model("payments", "Refund")
    refund.objects.using(schema_editor.connection.alias).filter(
        Q(external_refund_id__isnull=True) | Q(external_refund_id=""),
        status="pending", provider__in=("stripe", "razorpay"),
        dispatch_requested=False, dispatch_attempted_at__isnull=True,
    ).update(dispatch_requested=True, dispatch_attempted_at=F("created_at"), external_refund_id=None)


class Migration(migrations.Migration):
    dependencies = [("payments", "0059_refund_dispatch_intent")]
    operations = [migrations.RunPython(recover_legacy_refunds, migrations.RunPython.noop)]
