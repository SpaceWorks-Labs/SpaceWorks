from django.db import migrations, models


SUBJECT_TABLES = {
    "event_registration": "events_eventregistration",
    "event_deposit": "events_eventregistration",
    "event_order": "events_eventorder",
    "event_venue_fee": "events_eventvenuefee",
    "submission_fee": "events_hackathonsubmission",
    "team_registration": "events_hackathonteam",
}

BACKFILL = """
ALTER TABLE payments_payment DISABLE TRIGGER payments_payment_terminal_guard;
ALTER TABLE payments_ledgerentry DISABLE TRIGGER payments_ledgerentry_l5_guard;
UPDATE payments_ledgerentry l SET event_id_snapshot = e.id
FROM events_event e WHERE l.event_id = e.id AND l.makerspace_id = e.makerspace_id;
ALTER TABLE payments_ledgerentry ENABLE TRIGGER payments_ledgerentry_l5_guard;
""" + "\n".join(f"""
UPDATE payments_payment p SET event_id_snapshot = e.id
FROM {table} s JOIN events_event e ON s.event_id = e.id
WHERE p.subject_type = '{subject}' AND p.subject_id = s.id AND p.makerspace_id = e.makerspace_id;
""" for subject, table in SUBJECT_TABLES.items()) + """
ALTER TABLE payments_payment ENABLE TRIGGER payments_payment_terminal_guard;
"""

IMMUTABLE = """
CREATE FUNCTION payments_event_snapshot_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.event_id_snapshot IS DISTINCT FROM NEW.event_id_snapshot THEN
    RAISE EXCEPTION 'event money snapshot is immutable';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER payments_event_snapshot_immutable BEFORE UPDATE ON payments_payment
FOR EACH ROW EXECUTE FUNCTION payments_event_snapshot_immutable();
CREATE TRIGGER payments_ledger_event_snapshot_immutable BEFORE UPDATE ON payments_ledgerentry
FOR EACH ROW EXECUTE FUNCTION payments_event_snapshot_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("payments", "0054_donation_pledge_idempotency"), ("events", "0102_active_registration_email")]
    operations = [
        migrations.AddField("payment", "event_id_snapshot", models.PositiveBigIntegerField(null=True, blank=True, editable=False)),
        migrations.AddField("ledgerentry", "event_id_snapshot", models.PositiveBigIntegerField(null=True, blank=True, editable=False)),
        migrations.RunSQL(BACKFILL, reverse_sql=migrations.RunSQL.noop),
        migrations.RunSQL(IMMUTABLE, reverse_sql=(
            "DROP TRIGGER payments_ledger_event_snapshot_immutable ON payments_ledgerentry; "
            "DROP TRIGGER payments_event_snapshot_immutable ON payments_payment; "
            "DROP FUNCTION payments_event_snapshot_immutable();"
        )),
        migrations.RemoveConstraint("refundcase", "refund_case_one_due_per_payment"),
        migrations.AddConstraint("refundcase", models.UniqueConstraint(
            fields=["payment"], condition=models.Q(kind="due", separate_capture=False),
            name="refund_case_one_due_per_payment",
        )),
        migrations.RemoveConstraint("eventpayoutobligationrevision", "payout_revision_kind_shape"),
        migrations.AddConstraint("eventpayoutobligationrevision", models.CheckConstraint(
            condition=(models.Q(kind="decision", decision_uuid__isnull=False, decision_revision__isnull=False)
                       | models.Q(kind="cancellation", decision_uuid__isnull=True, decision_revision__isnull=True)),
            name="payout_revision_kind_shape",
        )),
    ]
