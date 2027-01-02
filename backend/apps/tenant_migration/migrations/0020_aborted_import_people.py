"""A merged shell that came with an aborted import may go with the purge of that space (decision 2305).

Everywhere else inert shells are still retained, never deleted. Both transaction-local settings must
name the same space, and only the purge of an aborted import sets the second one.
"""
from django.db import migrations

from apps.accounts.migrations._0049_unified_guards import GUARD_CONTEXT

REFUSED = "IF OLD.account_kind = 'staff' OR OLD.merged_into_id IS NOT NULL THEN"
ALLOWED = """IF (OLD.account_kind = 'staff' OR OLD.merged_into_id IS NOT NULL)
           AND (COALESCE(current_setting('app.import_people_purge_makerspace_id', true), '') = ''
                OR current_setting('app.import_people_purge_makerspace_id', true)
                   IS DISTINCT FROM current_setting('app.tenant_purge_makerspace_id', true)) THEN"""
FUNCTION = GUARD_CONTEXT[:GUARD_CONTEXT.index("DROP TRIGGER")]
if FUNCTION.count(REFUSED) != 1:
    raise RuntimeError("The account guard changed; rebuild this migration on its current body.")


class Migration(migrations.Migration):
    dependencies = [
        ("tenant_migration", "0019_import_finalization_attempts"),
        ("accounts", "0076_end_manager_passwords"),
    ]

    operations = [migrations.RunSQL(FUNCTION.replace(REFUSED, ALLOWED), FUNCTION)]
