"""Orders whose reminder fell due before this update get none.

Until now a space that never saved its shop settings sent no pickup reminder, so its old
uncollected orders would all be due at once. They are marked as past those steps. Spaces with
saved settings were already served and are left alone.
"""
from datetime import timedelta

from django.db import migrations
from django.utils import timezone


def mark_passed_steps(apps, schema_editor):
    alias, now = schema_editor.connection.alias, timezone.now()
    ShopOrder = apps.get_model("shop", "ShopOrder")
    saved = apps.get_model("shop", "ShopSettings").objects.using(alias).values("makerspace_id")
    rows = ShopOrder.objects.using(alias).filter(status__in=("paid", "ready"), reminders_sent__lt=2).exclude(
        makerspace_id__in=saved)
    rows.filter(paid_at__lte=now - timedelta(days=7)).update(reminders_sent=2)
    rows.filter(reminders_sent=0, paid_at__lte=now - timedelta(days=3)).update(reminders_sent=1)


class Migration(migrations.Migration):
    dependencies = [("shop", "0009_cash_session_one_open_drawer")]

    operations = [migrations.RunPython(mark_passed_steps, migrations.RunPython.noop)]
