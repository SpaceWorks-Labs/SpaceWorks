"""A cash refund is held against the refunds of the regular payment only.

Money that arrived a second time (`capture_payment_key`) is returned on its own balance. `Refund.counted_total` already
leaves it out; the guard counted it, so the desk's cash refund after such a return was refused by the database.
"""
from importlib import import_module

from django.db import migrations

GUARD_SQL = """
CREATE OR REPLACE FUNCTION payments_manual_refund_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE charge payments_payment%ROWTYPE; previous payments_refund%ROWTYPE; counted numeric;
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.provider <> 'manual' THEN RETURN OLD; END IF;
    IF current_setting('app.allow_immutable_delete', true) = 'on' THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'manual refunds are append-only';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.provider = 'manual' OR NEW.provider = 'manual' OR
       NEW.amends_id IS DISTINCT FROM OLD.amends_id THEN
      RAISE EXCEPTION 'manual refunds are append-only';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.provider <> 'manual' THEN
    IF NEW.amends_id IS NOT NULL THEN RAISE EXCEPTION 'only manual receipts can amend'; END IF;
    RETURN NEW;
  END IF;
  SELECT * INTO charge FROM payments_payment WHERE id = NEW.payment_id FOR UPDATE;
  IF charge.status <> 'paid_offline' OR NEW.currency <> charge.currency THEN
    RAISE EXCEPTION 'manual refund must match an offline-settled charge';
  END IF;
  IF NEW.amends_id IS NOT NULL THEN
    SELECT * INTO previous FROM payments_refund WHERE id = NEW.amends_id;
    IF NOT FOUND OR previous.provider <> 'manual' OR previous.payment_id <> NEW.payment_id OR
       previous.amount <> NEW.amount OR previous.currency <> NEW.currency OR
       previous.id = NEW.id OR EXISTS(SELECT 1 FROM payments_refund WHERE amends_id = previous.id) THEN
      RAISE EXCEPTION 'correction must replace the same effective manual refund';
    END IF;
  END IF;
  SELECT COALESCE(SUM(r.amount), 0) INTO counted FROM payments_refund r
    WHERE r.payment_id = NEW.payment_id AND r.status IN ('pending', 'succeeded')
      AND r.capture_payment_key = ''
      AND (NEW.amends_id IS NULL OR r.id <> NEW.amends_id)
      AND NOT EXISTS(SELECT 1 FROM payments_refund child WHERE child.amends_id = r.id);
  IF counted + NEW.amount > charge.amount THEN
    RAISE EXCEPTION 'refunds exceed the payment amount';
  END IF;
  RETURN NEW;
END; $$;
"""


# The reverse puts back the direct predecessor, 0063.
_late = import_module("apps.payments.migrations.0063_provider_refund_reversal")
BEFORE = _late.PREVIOUS.replace(_late.MANUAL_ONLY, _late.LATE_FAILURE)


class Migration(migrations.Migration):
    dependencies = [("payments", "0065_rollback_defaults")]
    operations = [migrations.RunSQL(GUARD_SQL, BEFORE)]
