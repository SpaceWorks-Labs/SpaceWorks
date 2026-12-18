"""Round 17: direct-reader cases written for the resolved dynamic reads (see `dynamic_events_census_D13`).

`events/feature_gates.require_feature(event, key)` reads only `event.makerspace`, so a stand-in event with a real tenant is
the honest subject. Its two keys outside the events app (`loans.enabled`, `machines.time_booking`) come from the command
dependency table; every events-owned key is a same-app read and needs no cross-app proof.
"""
from types import SimpleNamespace

from tests.census.r14_support_census_D13 import D, feat, fresh, ok_or, raised


def _event_feature(space, key):
    from apps.events.feature_gates import require_feature
    return raised(lambda: require_feature(SimpleNamespace(makerspace=fresh(space)), feat(key)))


def _declared(space, key):
    """`admit_declared` for a system command whose only dependency is `key`: a module goes to require_module, a dotted
    capability to the event feature gate, both against the target event's makerspace."""
    from apps.events.services_capability_rules import admit_declared
    target = SimpleNamespace(makerspace=fresh(space))
    return raised(lambda: admit_declared(target, ('@authority:system', feat(key)), revalidate=None, paid_order_id=None,
                                         actor=None, context={}))


CASES = {
    'r21_admit_declared': D(('apps/events/services_capability_rules.py', 'admit_declared'),
                            ('bookings', 'event_reimbursements', 'machines', 'request_workflow',
                             'feature:loans.enabled', 'feature:machines.time_booking'), _declared, ok_or('SurfaceOff')),
    'r21_event_feature_gate': D(('apps/events/feature_gates.py', 'require_feature'),
                                ('feature:loans.enabled', 'feature:machines.time_booking'), _event_feature,
                                ok_or('SurfaceOff')),
}
