"""The one change the encryption backfill may make to an append-only record (decision 2450).

A table's own trigger asks this function. It answers yes only when the transaction names exactly this
row, every column outside the protected ones is the same, and each changed protected column goes from
plain text to a complete encrypted value. Decrypting or re-encrypting is never allowed.
"""
from django.db import migrations

SQL = r"""
CREATE OR REPLACE FUNCTION pii_backfill_row_allowed(
    table_name text, row_id bigint, before_row jsonb, after_row jsonb, protected text[])
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE
    sealed constant text := '^pii:gcm:v1:[1-9][0-9]{0,9}:[A-Za-z0-9_-]{16}:[A-Za-z0-9_-]{22,}$';
    field_name text;
    changed boolean := FALSE;
BEGIN
    IF current_setting('app.pii_backfill_row', true) IS DISTINCT FROM (table_name || ':' || row_id)
       OR (before_row - protected) IS DISTINCT FROM (after_row - protected) THEN
        RETURN FALSE;
    END IF;
    FOREACH field_name IN ARRAY protected LOOP
        IF (before_row -> field_name) IS DISTINCT FROM (after_row -> field_name) THEN
            IF COALESCE(before_row ->> field_name, '') = '' OR (before_row ->> field_name) ~ sealed
               OR COALESCE(after_row ->> field_name, '') !~ sealed THEN
                RETURN FALSE;
            END IF;
            changed := TRUE;
        END IF;
    END LOOP;
    RETURN changed;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [("encryption", "0012_key_rotation_state")]
    operations = [migrations.RunSQL(
        SQL, "DROP FUNCTION IF EXISTS pii_backfill_row_allowed(text, bigint, jsonb, jsonb, text[]);")]
