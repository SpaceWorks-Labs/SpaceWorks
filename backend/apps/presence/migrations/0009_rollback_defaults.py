from django.db import migrations, models

# 0.9.3 inserts a session without `account`. A column default cannot copy another column, so a trigger
# fills it from `member`; the column itself no longer refuses a row before the trigger is in place.
FORWARD = """
CREATE OR REPLACE FUNCTION presence_session_fill_account() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.account_id IS NULL THEN
        NEW.account_id := NEW.member_id;
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS presence_session_fill_account ON presence_presencesession;
CREATE TRIGGER presence_session_fill_account BEFORE INSERT ON presence_presencesession
    FOR EACH ROW EXECUTE FUNCTION presence_session_fill_account();
ALTER TABLE presence_presencesession ALTER COLUMN account_id DROP NOT NULL;
"""
REVERSE = """
DROP TRIGGER IF EXISTS presence_session_fill_account ON presence_presencesession;
DROP FUNCTION IF EXISTS presence_session_fill_account();
ALTER TABLE presence_presencesession ALTER COLUMN account_id SET NOT NULL;
"""


class Migration(migrations.Migration):
    """Code from before the added columns must still be able to insert after a failed update goes back."""

    dependencies = [("presence", "0008_staff_screen_privacy")]

    operations = [
        migrations.RunSQL(FORWARD, REVERSE),
    ]
