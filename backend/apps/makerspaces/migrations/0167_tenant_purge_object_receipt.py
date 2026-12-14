from django.db import migrations, models


GUARD = """
CREATE FUNCTION makerspaces_purge_receipt_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Tenant purge object receipts are permanent';
    END IF;
    IF (to_jsonb(NEW) - ARRAY['next_reconcile_at', 'last_reconciled_at']) IS DISTINCT FROM
       (to_jsonb(OLD) - ARRAY['next_reconcile_at', 'last_reconciled_at']) THEN
        RAISE EXCEPTION 'Tenant purge object receipt identity is immutable';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER makerspaces_purge_receipt_guard
BEFORE UPDATE OR DELETE ON makerspaces_tenantpurgeobjectreceipt
FOR EACH ROW EXECUTE FUNCTION makerspaces_purge_receipt_guard();

ALTER TABLE makerspaces_tenantpurgeobjectreceipt
    ENABLE ALWAYS TRIGGER makerspaces_purge_receipt_guard;
"""


class Migration(migrations.Migration):
    dependencies = [("makerspaces", "0166_membership_application_file")]
    operations = [
        migrations.CreateModel(
            name="TenantPurgeObjectReceipt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("source_makerspace_id_snapshot", models.PositiveBigIntegerField()),
                ("storage_endpoint", models.CharField(blank=True, max_length=512)),
                ("bucket", models.CharField(max_length=255)),
                ("object_key", models.CharField(max_length=1024)),
                ("next_reconcile_at", models.DateTimeField(db_index=True)),
                ("last_reconciled_at", models.DateTimeField(null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"indexes": [
                models.Index(fields=["bucket", "object_key"], name="tenant_purge_locator_idx"),
                models.Index(fields=["source_makerspace_id_snapshot"], name="tenant_purge_source_idx"),
            ]},
        ),
        migrations.RunSQL(
            GUARD,
            "DROP TRIGGER makerspaces_purge_receipt_guard ON makerspaces_tenantpurgeobjectreceipt; "
            "DROP FUNCTION makerspaces_purge_receipt_guard();",
        ),
    ]
