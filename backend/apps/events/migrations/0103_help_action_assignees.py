from django.db import migrations, models


ASSIGNMENT_GUARD = """
CREATE FUNCTION events_help_action_assignment_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (
      SELECT 1 FROM unnest(ARRAY[NEW.from_assignment_id, NEW.to_assignment_id]) AS ids(assignment_id)
      WHERE ids.assignment_id IS NOT NULL AND NOT EXISTS (
          SELECT 1 FROM events_eventroleassignment a
          WHERE a.id = ids.assignment_id AND a.event_id = NEW.event_id
            AND a.makerspace_id = NEW.makerspace_id AND a.role = 'mentor'
      )
  ) THEN
    RAISE EXCEPTION 'help action assignment scope mismatch' USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER events_help_action_assignment_scope
BEFORE INSERT ON events_eventhelpaction
FOR EACH ROW EXECUTE FUNCTION events_help_action_assignment_guard();
"""

DROP_GUARD = """
DROP TRIGGER events_help_action_assignment_scope ON events_eventhelpaction;
DROP FUNCTION events_help_action_assignment_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("events", "0102_active_registration_email")]

    operations = [
        migrations.AddField(
            model_name="eventhelpaction", name="from_assignment",
            field=models.ForeignKey(to="events.eventroleassignment", null=True, blank=True,
                                    on_delete=models.RESTRICT, related_name="+"),
        ),
        migrations.AddField(
            model_name="eventhelpaction", name="to_assignment",
            field=models.ForeignKey(to="events.eventroleassignment", null=True, blank=True,
                                    on_delete=models.RESTRICT, related_name="+"),
        ),
        migrations.RunSQL(ASSIGNMENT_GUARD, DROP_GUARD),
    ]
