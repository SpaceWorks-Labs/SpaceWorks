"""Round 24A shard 25 (decisions 627, 760, 898): label-printer result clocks (ELAPSED seconds on a real enrolled label printer in a New York space).

``services_label_results.report_result``  a terminal result stamps ``completed_at = now`` (the clock instant); a retryable failure requeues the command at ``retry_at(now, attempts)``, i.e.
``now + min(3600, 2 ** attempts)`` ELAPSED seconds (never a local day)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import EDGE
from tests.census.scenarios_census_D04 import key


def _acknowledged(world):
    """The next label of the batch: created, leased and acknowledged through the services (no HTTP)."""
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_label_commands import create_label_command
    label, _created = create_label_command(world["actor"], world["batch"].pk, device_id=world["device"].pk, request_id=uuid4())
    lease = lease_command(world["principal"])
    assert lease["label_command_id"] == label.pk
    acknowledge(world["principal"], label.command_id, lease["lease_token"])
    return label


def report(invoke, case, patch):
    from apps.devices.models import LabelPrintCommand
    from apps.devices.serializers_labels import RESULT_MESSAGES
    from apps.devices.services_commands import retry_at
    from tests.devices.helpers_labels import label_case
    world = label_case("r24a-" + uuid4().hex[:10], acknowledged=True)  # ONE enrolled printer: a second signed enrolment is refused once locks are held
    end = case.bounds[1]
    label = world["label"]
    for at in (end - EDGE, end):  # the clock is the explicit ``now`` of the service; the next command is only leased once the previous one is finished (one in flight)
        invoke(world["principal"], label.pk, operation_id=uuid4(), outcome="succeeded", result_code="ok", now=at)
        done = LabelPrintCommand.objects.get(pk=label.pk)
        assert (done.result, done.completed_at) == ("succeeded", at), (case.name, at)  # the clock instant
        label = _acknowledged(world)
    attempts = LabelPrintCommand.objects.get(pk=label.pk).command.attempts
    code = next(name for name in RESULT_MESSAGES if name != "ok")
    invoke(world["principal"], label.pk, operation_id=uuid4(), outcome="retryable_failed", result_code=code, now=end)
    command = LabelPrintCommand.objects.get(pk=label.pk).command
    assert command.next_attempt_at == end + timedelta(seconds=min(3600, 2 ** min(attempts, 12))) == retry_at(end, attempts), case.name  # elapsed seconds


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("devices.services_label_results", "report_result", report),))
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/devices/services_label_results.py::report_result",  # services_label_results.report_payload
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
