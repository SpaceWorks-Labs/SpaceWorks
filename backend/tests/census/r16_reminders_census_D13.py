"""Round 16: `reminder_sweeper._source_enabled` reads the module / capability each registered ReminderSource names.

The concrete vocabulary is resolved from the ReminderSource constructors (`reminder_keys_census_D13`). Each key is
proved by running the REAL reader with a source that names exactly that key: the tenant answers True while it is on
and False once it is off (a core module answers True throughout, which `reader_cycle` pins with the uninstall refusal).
"""
from types import SimpleNamespace

from tests.census.r16_support_census_D13 import feat, fresh, value_case

MODULES = ('bookings', 'event_reimbursements', 'events', 'machines', 'membership', 'public_inventory',
           'request_workflow', 'staff_admin')
FEATURE_KEYS = tuple('feature:' + key for key in (
    'billing.reminders', 'bookings.room_maintenance_reminders', 'events.mentoring', 'events.volunteering',
    'inventory.maintenance_reminders', 'inventory.notify_when_back',
    'maintenance.reminders', 'membership.auto_renew', 'membership.lifecycle_mail'))


def _source_enabled(space, key):
    from apps.makerspaces.capabilities import FEATURES
    from apps.operations.reminder_sweeper import _source_enabled
    if key.startswith('feature:'):
        source = SimpleNamespace(module=FEATURES[feat(key)].parent_module or 'machines', requires_notifications=False,
                                 feature=feat(key))
    else:
        source = SimpleNamespace(module=key, requires_notifications=False, feature=None)
    return _source_enabled(fresh(space), source)


CASES = {
    'r16_reminder_source_enabled': value_case('apps/operations/reminder_sweeper.py', '_source_enabled',
                                              MODULES + FEATURE_KEYS, _source_enabled),
}
