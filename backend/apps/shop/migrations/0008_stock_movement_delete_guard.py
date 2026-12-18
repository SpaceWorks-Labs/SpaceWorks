"""Complete the movement guard without changing its existing UPDATE/SET_NULL rules."""
from django.db import migrations


SQL = """
CREATE FUNCTION shop_stockmovement_delete_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF current_setting('app.allow_immutable_delete', true) = 'on' THEN RETURN OLD; END IF;
  RAISE EXCEPTION 'shop stock movements are append-only';
END; $$;
CREATE TRIGGER shop_stockmovement_delete_guard BEFORE DELETE ON shop_shopstockmovement
FOR EACH ROW EXECUTE FUNCTION shop_stockmovement_delete_guard();
"""
REVERSE = """
DROP TRIGGER shop_stockmovement_delete_guard ON shop_shopstockmovement;
DROP FUNCTION shop_stockmovement_delete_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("shop", "0007_order_request_fingerprint")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
