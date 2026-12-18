"""Freeze replay intent independently of the order's immutable price quote."""
from django.db import migrations, models


GUARD = """
CREATE OR REPLACE FUNCTION shop_order_l22_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.pricing_snapshot IS DISTINCT FROM OLD.pricing_snapshot
     OR NEW.total IS DISTINCT FROM OLD.total
     {fingerprint_guard} THEN
    RAISE EXCEPTION 'a shop order quote is frozen once placed';
  END IF;
  RETURN NEW;
END; $$;
"""


class Migration(migrations.Migration):
    dependencies = [("shop", "0006_shopsettings_plural")]

    operations = [
        migrations.AddField(
            model_name="shoporder", name="request_fingerprint",
            field=models.CharField(max_length=64, blank=True, default="", db_default="", editable=False),
        ),
        migrations.RunSQL(
            GUARD.format(fingerprint_guard="OR NEW.request_fingerprint IS DISTINCT FROM OLD.request_fingerprint"),
            GUARD.format(fingerprint_guard=""),
        ),
    ]
