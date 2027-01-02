"""Let a one-space restore put back history that stayed on a merged account (backend-B16-r2 F3)."""

from django.db import migrations

from ._space_restore_member_guards import FORWARD, REVERSE


class Migration(migrations.Migration):
    # The last migrations that defined each guard; the merge columns come from accounts 0049.
    dependencies = [
        ("backup", "0042_key_copy_confirmation"),
        ("accounts", "0049_unified_accounts_schema"),
        ("event_reimbursements", "0003_reimbursement_guards"),
        ("events", "0056_stage_runtime"),
        ("payments", "0030_finance_cleanup_policy_receipts"),
    ]
    operations = [migrations.RunSQL(FORWARD, REVERSE)]
