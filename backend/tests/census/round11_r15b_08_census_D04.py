"""Round 15 lane B shard 08 (decisions 760, 898): notification eligibility re-checks on a stored expiry instant.

The collaborators that load the row, check the settings / recipients and compare the revision are replaced by fixed answers that all say "eligible"; the ONLY thing left to decide the
outcome is the function's own comparison of the row's ``expires_at`` with ``timezone.now()``, so a wrong operator or a UTC-day shortcut flips the verdict at the boundary.

* ``operations.notifications_p2_reports.eligible``   a scheduled-report notice is eligible only while ``delivery.expires_at > now`` (strict)
* ``makerspaces.notifications_p2_vouches.eligible``  a vouch notice is dead once ``row.expires_at <= now`` (inclusive)
"""
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key


def _reports(operation):
    def exercise(invoke, case, patch):
        from apps.operations import notifications_p2_reports as module
        from apps.operations import report_schedule_services as services
        end = case.bounds[1]
        envelope = NS(event="scheduled_report", revision="r1", recipient_id=7)
        delivery = NS(object_key="census/key", expires_at=end, schedule=NS(report_key="census", is_active=True))
        patch.setattr(module, "load", lambda env: delivery)
        patch.setattr(module, "source_revision", lambda row: "r1")
        patch.setattr(module, "recipients", lambda schedule, definition, user_id=None: iter([NS(pk=7)]))
        patch.setattr(services, "_skip_reason", lambda schedule, definition: None)
        import django.utils.timezone as clock
        for at, expected in ((end - EDGE, True), (end, False), (end + EDGE, False)):
            patch.setattr(clock, "now", lambda _at=at: _at)
            assert invoke(envelope) is expected, at
        patch.setattr(clock, "now", lambda: end - EDGE)
        assert invoke(NS(event="scheduled_report", revision="other", recipient_id=7)) is False  # the stub is otherwise eligible
    return callable_case(operation, exercise)


def _vouches(operation):
    def exercise(invoke, case, patch):
        from apps.makerspaces import membership_admission_settings as settings
        from apps.makerspaces import membership_vouching as vouching
        from apps.makerspaces import notifications_p2_vouches as module
        end = case.bounds[1]
        found = NS(pk=3, created_at=end, expires_at=end, makerspace=NS(), request=NS(user_id=9, state="requested", selected_plan=None))
        found_set = NS(filter=lambda **given: NS(exists=lambda: True))
        envelope = NS(event="vouched", audience="staff", recipient_id=9, revision="r1")
        patch.setattr(module, "load", lambda env: found)
        patch.setattr(module, "revision", lambda *parts: "r1")
        patch.setattr(settings, "settings_for", lambda space: NS())
        patch.setattr(settings, "vouching_on", lambda space, policy: True)
        from apps.makerspaces import membership_plan_policy
        patch.setattr(membership_plan_policy, "plan_policy", lambda space, plan, policy: policy)  # e8a20c06d
        patch.setattr(vouching, "valid_vouches", lambda request, policy, **_more: found_set)
        import django.utils.timezone as clock
        for at, expected in ((end - EDGE, True), (end, False), (end + EDGE, False)):
            patch.setattr(clock, "now", lambda _at=at: _at)
            assert invoke(envelope) is expected, at
    return callable_case(operation, exercise)


_R, _V = "operations.notifications_p2_reports", "makerspaces.notifications_p2_vouches"
CASES = {
    key(_R, "eligible"): _reports(key(_R, "eligible")),
    key(_V, "eligible"): _vouches(key(_V, "eligible")),
}
