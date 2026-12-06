"""Stock history is append-only, with the existing tenant-purge DELETE scope."""
from django.db import migrations


SQL = """
CREATE FUNCTION operations_stock_ledger_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_row jsonb := to_jsonb(OLD); new_row jsonb := to_jsonb(NEW); col text;
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF current_setting('app.allow_immutable_delete', true) = 'on' THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'stock ledger rows are append-only';
  END IF;
  -- Only the schema's SET_NULL references may detach; the recorded facts stay.
  FOREACH col IN ARRAY TG_ARGV LOOP
    IF (new_row -> col) IS DISTINCT FROM (old_row -> col)
       AND jsonb_typeof(new_row -> col) <> 'null' THEN
      RAISE EXCEPTION 'stock ledger rows are append-only';
    END IF;
    old_row := old_row - col;
    new_row := new_row - col;
  END LOOP;
  IF new_row IS DISTINCT FROM old_row THEN
    RAISE EXCEPTION 'stock ledger rows are append-only';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER operations_adjustment_append_only BEFORE UPDATE OR DELETE ON operations_inventoryadjustment
FOR EACH ROW EXECUTE FUNCTION operations_stock_ledger_guard('created_by_id', 'stocktake_id', 'transfer_id');
CREATE TRIGGER operations_stocktake_ledger_append_only BEFORE UPDATE OR DELETE ON operations_stocktakeledgerentry
FOR EACH ROW EXECUTE FUNCTION operations_stock_ledger_guard('created_by_id');
"""
REVERSE = """
DROP TRIGGER operations_adjustment_append_only ON operations_inventoryadjustment;
DROP TRIGGER operations_stocktake_ledger_append_only ON operations_stocktakeledgerentry;
DROP FUNCTION operations_stock_ledger_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("operations", "0017_plain_admin_names")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
