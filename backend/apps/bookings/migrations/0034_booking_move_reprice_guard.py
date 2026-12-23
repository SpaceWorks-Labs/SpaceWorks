"""Decision 2186: a moved PENDING booking freezes its quote again.

The price stays frozen for every other write; only the locked move sets the transaction-local
`app.allow_booking_reprice`, and only while the booking is still waiting for approval.
"""
from django.db import migrations

FROZEN = """
CREATE OR REPLACE FUNCTION bookings_booking_price_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.pricing_snapshot IS DISTINCT FROM OLD.pricing_snapshot THEN
    RAISE EXCEPTION 'a booking requested price is frozen';
  END IF;
  RETURN NEW;
END; $$;
"""

WITH_MOVE = """
CREATE OR REPLACE FUNCTION bookings_booking_price_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.pricing_snapshot IS DISTINCT FROM OLD.pricing_snapshot THEN
    IF current_setting('app.allow_booking_reprice', true) = 'on'
       AND OLD.status = 'pending' AND NEW.status = 'pending' THEN
      RETURN NEW;
    END IF;
    RAISE EXCEPTION 'a booking requested price is frozen';
  END IF;
  RETURN NEW;
END; $$;
"""


class Migration(migrations.Migration):
    dependencies = [("bookings", "0033_space_clone_replay")]

    operations = [migrations.RunSQL(WITH_MOVE, FROZEN)]
