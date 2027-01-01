"""Machine usage stays append-only; only the encryption backfill may replace its protected text (decision 2450)."""
from django.db import migrations

FORWARD = """
CREATE OR REPLACE FUNCTION machine_usage_entry_reject_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF pii_backfill_row_allowed(TG_TABLE_NAME::text, OLD.id, to_jsonb(OLD), to_jsonb(NEW),
        ARRAY['requester_name', 'contact_email', 'contact_phone', 'note']) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'append-only/immutable table: % not allowed', TG_OP;
END;
$$;
DROP TRIGGER IF EXISTS machine_usage_entry_no_update ON machines_machineusageentry;
CREATE TRIGGER machine_usage_entry_no_update BEFORE UPDATE ON machines_machineusageentry
FOR EACH ROW EXECUTE FUNCTION machine_usage_entry_reject_update();
"""
REVERSE = """
DROP TRIGGER IF EXISTS machine_usage_entry_no_update ON machines_machineusageentry;
CREATE TRIGGER machine_usage_entry_no_update BEFORE UPDATE ON machines_machineusageentry
FOR EACH ROW EXECUTE FUNCTION machine_kernel_reject_mutation();
DROP FUNCTION IF EXISTS machine_usage_entry_reject_update();
"""


class Migration(migrations.Migration):
    dependencies = [("machines", "0050_rollback_defaults"), ("encryption", "0013_append_only_backfill")]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
