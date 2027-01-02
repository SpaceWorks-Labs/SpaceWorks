"""Round 34 lane D shard 02 (decisions 627, 760, 1016): native member push (the ``tests/notifications/test_support_m1b.push_case`` world, called through its raw fixture body), real function bodies.

* ``tasks.sweep_member_push``  a retrying parent is re-enqueued when its ``next_attempt_at`` is empty or ``<= now`` (inclusive: untouched at ``now + 1us``, enqueued at ``now``), and a child ``sending`` lease is held
  once ``lease_until <= now`` (inclusive; the parent is then quarantined with ``ambiguous_timeout``), kept at ``now + 1us``
* ``envelope_push_transport.send_child``  a provider-rejected (invalid) token deactivates the exact device and stamps ``invalidated_at`` with the call instant
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


@contextmanager
def push_world(patch, at, provider="fcm"):
    """The shared ``push_case`` fixture body, built after the clock is frozen (no pytest request)."""
    from django.test import TestCase
    from tests.census.round11_r34d_world_census_D04 import SettingsShim, raw_fixture
    from tests.notifications import test_support_m1b as support
    freeze(patch, at)
    raw = raw_fixture(support.push_case)
    wrapper = SettingsShim()
    try:
        yield raw(wrapper, patch, lambda execute=False: TestCase.captureOnCommitCallbacks(execute=execute), SimpleNamespace(param=provider))
    finally:
        wrapper.finalize()


def _child(case):
    from apps.notifications.models_push import MemberPushDelivery
    case.prepare()
    return MemberPushDelivery.objects.create(envelope_delivery=case.parent, push_device=case.device)


def sweep(scenario, patch):
    from apps.integrations.models_contract import NotificationDelivery
    from apps.notifications.models_push import MemberPushDelivery
    from apps.notifications.tasks import sweep_member_push
    at = scenario.now
    with push_world(patch, at) as case:
        child = _child(case)
        for due, enqueued in ((at + EDGE, 0), (at, 1), (None, 1)):
            case.parent_queue.reset_mock()
            NotificationDelivery.objects.filter(pk=case.parent.pk).update(state="retrying", next_attempt_at=due)
            assert sweep_member_push()["enqueued"] == enqueued, (scenario.name, due)
            assert case.parent_queue.call_count == enqueued, (scenario.name, due)
        # Lease expiry: held strictly from `lease_until == now`, parent quarantined; one microsecond earlier it is still in flight.
        for lease, status in ((at + EDGE, "sending"), (at, "held")):
            MemberPushDelivery.objects.filter(pk=child.pk).update(status="sending", attempts=1, lease_until=lease, retryable=False)
            NotificationDelivery.objects.filter(pk=case.parent.pk).update(state="retrying", retryable=True, next_attempt_at=at + EDGE)
            sweep_member_push()
            assert MemberPushDelivery.objects.get(pk=child.pk).status == status, (scenario.name, lease)
            assert (NotificationDelivery.objects.get(pk=case.parent.pk).state == "held") is (status == "held"), (scenario.name, lease)
        parent = NotificationDelivery.objects.get(pk=case.parent.pk)
        assert parent.last_error == "ambiguous_timeout" and parent.retryable is False and parent.next_attempt_at is None


def send_child(scenario, patch):
    from uuid import uuid4
    from apps.integrations.models import PlatformPushSettings
    from apps.notifications.envelope_push_leases import claim
    from apps.notifications.envelope_push_transport import send_child as function
    from apps.notifications.models_push import MemberPushDelivery
    at = scenario.now
    with push_world(patch, at) as case:
        child = _child(case)
        case.status, case.error = 404, {"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}
        target = MemberPushDelivery.objects.filter(pk=child.pk, envelope_delivery_id=case.parent.pk)
        token = claim(target)
        function(case.envelope, case.rendered, PlatformPushSettings.load(), case.device, None, target, token, uuid4())
        case.device.refresh_from_db()
        assert not case.device.active and case.device.invalidated_at == at, (scenario.name, case.device.invalidated_at)
        child.refresh_from_db()
        assert child.status == "failed" and child.last_error == "invalid_token" and not child.retryable and len(case.calls) == 1


_N = "notifications."
CASES = {key(_N + "tasks", "sweep_member_push"): sweep, key(_N + "envelope_push_transport", "send_child.record"): send_child}  # the closure is driven through its owner
DATABASE_CASES = set(CASES)
