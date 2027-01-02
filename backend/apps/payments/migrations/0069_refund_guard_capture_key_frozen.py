"""A refund stays on the capture it was made against (restores a check 0053 had).

0063 rewrote the whole guard from the text older than 0053 and dropped the UPDATE refusal for
`capture_payment_key`; 0066 and 0068 carried that on, so only the model still refused the move.
A moved key takes a refund out of one balance and into another.
"""
from importlib import import_module

from django.db import migrations

BEFORE = import_module("apps.payments.migrations.0068_refund_guard_late_failure_again").GUARD_SQL
AMENDS = "       NEW.amends_id IS DISTINCT FROM OLD.amends_id THEN"
FROZEN = ("       NEW.amends_id IS DISTINCT FROM OLD.amends_id OR\n"
          "       NEW.capture_payment_key IS DISTINCT FROM OLD.capture_payment_key THEN")
assert BEFORE.count(AMENDS) == 1
GUARD_SQL = BEFORE.replace(AMENDS, FROZEN)


class Migration(migrations.Migration):
    dependencies = [("payments", "0068_refund_guard_late_failure_again")]
    operations = [migrations.RunSQL(GUARD_SQL, BEFORE)]
