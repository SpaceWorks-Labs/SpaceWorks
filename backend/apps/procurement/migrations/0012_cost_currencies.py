from django.db import migrations, models

from apps.analytics.migration_support import drop_views_operation, restore_views_operation
from apps.payments.money_model import MoneyDecimalField


def backfill_cost_currencies(apps, schema_editor):
    alias = schema_editor.connection.alias
    items = apps.get_model("procurement", "ToBuyItem").objects.using(alias)
    entries = apps.get_model("payments", "LedgerEntry").objects.using(alias)
    from django.db.models import CharField, OuterRef, Subquery
    from apps.payments.money import quantize_money
    from django.db.models.functions import Cast

    expense = entries.filter(makerspace_id=OuterRef("makerspace_id"), kind="expense",
                             source_kind="procurement.to_buy", source_id=Cast(OuterRef("pk"), CharField()),
                             voided_at__isnull=True)
    rows = items.annotate(ledger_currency=Subquery(expense.values("currency")[:1]),
                          ledger_amount=Subquery(expense.values("amount")[:1])).filter(ledger_currency__isnull=False)
    batch = []
    for item in rows.iterator(chunk_size=500):
        item.actual_currency = item.ledger_currency
        item.actual_unit_cost = quantize_money(item.ledger_amount / max(item.quantity, 1), item.ledger_currency)
        batch.append(item)
        if len(batch) == 500:
            items.bulk_update(batch, ["actual_unit_cost", "actual_currency"])
            batch.clear()
    if batch:
        items.bulk_update(batch, ["actual_unit_cost", "actual_currency"])


class Migration(migrations.Migration):
    dependencies = [("procurement", "0011_money_three_decimals"), ("payments", "0054_donation_pledge_idempotency")]
    operations = [
        drop_views_operation(),
        migrations.AlterField("tobuyitem", "estimated_unit_cost",
                              MoneyDecimalField(max_digits=13, decimal_places=3, null=True, blank=True)),
        migrations.AlterField("tobuyitem", "actual_unit_cost",
                              MoneyDecimalField(max_digits=13, decimal_places=3, null=True, blank=True)),
        migrations.AddField("tobuyitem", "estimated_currency", models.CharField(max_length=3, blank=True, default="")),
        migrations.AddField("tobuyitem", "actual_currency", models.CharField(max_length=3, blank=True, default="")),
        migrations.RunPython(backfill_cost_currencies, reverse_code=migrations.RunPython.noop),
        restore_views_operation(),
    ]
