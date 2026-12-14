from django.db import migrations, models


PROGRAMME_SUBJECTS = ("team_registration", "event_deposit")
GUARD = """
CREATE FUNCTION payments_guard_programme_generation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.programme_generation IS DISTINCT FROM OLD.programme_generation THEN
    RAISE EXCEPTION 'payment programme generation is immutable';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER payments_programme_generation_immutable BEFORE UPDATE OF programme_generation
ON payments_payment FOR EACH ROW EXECUTE FUNCTION payments_guard_programme_generation();
"""


class Migration(migrations.Migration):
    dependencies = [("payments", "0056_refund_request_key")]

    operations = [
        migrations.AddField("payment", "programme_generation", models.PositiveIntegerField(default=0, editable=False)),
        migrations.RemoveConstraint("payment", "payment_one_per_subject"),
        migrations.AddConstraint(
            "payment", models.UniqueConstraint(
                fields=["makerspace", "subject_type", "subject_id", "programme_generation"],
                condition=~models.Q(subject_type="makerspace_membership"), name="payment_one_per_subject",
            ),
        ),
        migrations.AddConstraint(
            "payment", models.CheckConstraint(
                condition=models.Q(programme_generation=0) | models.Q(subject_type__in=PROGRAMME_SUBJECTS),
                name="payment_programme_generation_subject",
            ),
        ),
        migrations.AddConstraint(
            "payment", models.UniqueConstraint(
                fields=["makerspace", "subject_type", "subject_id"],
                condition=models.Q(subject_type__in=PROGRAMME_SUBJECTS, status="pending"),
                name="payment_one_pending_programme",
            ),
        ),
        migrations.RunSQL(GUARD, "DROP FUNCTION payments_guard_programme_generation() CASCADE;"),
    ]
