"""The refund guard admits a late provider failure again (decision 2198).

0066 rewrote the whole function from the text older than 0063 and dropped the one amendment a provider refund may
have, so the database refused every report that a confirmed refund did not reach the payer.
"""
from importlib import import_module

from django.db import migrations

CAPTURES = import_module("apps.payments.migrations.0066_manual_refund_guard_captures").GUARD_SQL
_late = import_module("apps.payments.migrations.0063_provider_refund_reversal")
assert _late.MANUAL_ONLY in CAPTURES
GUARD_SQL = CAPTURES.replace(_late.MANUAL_ONLY, _late.LATE_FAILURE)


class Migration(migrations.Migration):
    dependencies = [("payments", "0067_duplicate_place_refund_cases")]
    operations = [migrations.RunSQL(GUARD_SQL, CAPTURES)]
