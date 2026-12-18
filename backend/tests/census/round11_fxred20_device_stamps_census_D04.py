"""Exact times on admitted printer operations, including idempotent retries."""
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def edges(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def leased_printer(slug, *, auto=False):
    from django.utils import timezone

    from apps.devices.services_commands import acknowledge, lease_command
    from tests.devices.printer_helpers import printer_case

    world = printer_case(slug, auto=auto)
    command = world["job"].command
    # The model field captures timezone.now at import, before the census freezes it.
    command.next_attempt_at = timezone.now()
    command.save(update_fields=["next_attempt_at"])
    principal = world["principal"]
    lease = lease_command(principal)
    assert lease is not None and lease["command_id"] == command.pk
    acknowledged = acknowledge(principal, command.pk, lease["lease_token"])
    assert (acknowledged.status, acknowledged.acknowledged_at) == ("acknowledged", command.next_attempt_at)
    return world


def attach(case, patch):
    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_integration_reports import _attach
    from tests.devices.sim_agent import integrated_case, started_request

    for index, at in enumerate(edges(case)):
        freeze(patch, at - timedelta(minutes=10))
        world = integrated_case(f"d04-attach-{case.name}-{index}")
        row = started_request(world)
        principal = DevicePrincipal.from_device(world["device"])
        freeze(patch, at)
        job = _attach(principal, row.pk, "census-run")
        assert (job.state, job.command.acknowledged_at) == ("awaiting", at)
        freeze(patch, at + EDGE)
        replay = _attach(principal, row.pk, "census-run")
        assert (replay.pk, replay.command.acknowledged_at) == (job.pk, at)


def apply_result(invoke, case, patch):
    from apps.devices.services_printer_reports import claim_result
    from tests.devices.printer_helpers import result_payload

    for index, at in enumerate(edges(case)):
        freeze(patch, at - timedelta(minutes=10))
        world = leased_printer(f"d04-apply-printer-{case.name}-{index}", auto=True)
        principal = world["principal"]
        claimed, fresh = claim_result(principal, world["job"].pk, result_payload(world))
        assert (fresh, claimed.state, claimed.applied_at) == (True, "reported", None)
        freeze(patch, at)
        row = invoke(principal, claimed.pk)
        row.refresh_from_db()
        world["request"].refresh_from_db()
        assert (row.state, row.applied_at, world["request"].status) == ("applied", at, "completed")
        freeze(patch, at + EDGE)
        assert invoke(principal, row.pk).applied_at == at


def claim(case, patch):
    from apps.devices.services_printer_reports import claim_result
    from tests.devices.printer_helpers import result_payload

    for index, at in enumerate(edges(case)):
        freeze(patch, at - timedelta(minutes=10))
        world = leased_printer(f"d04-claim-printer-{case.name}-{index}")
        data = result_payload(world)
        freeze(patch, at)
        row, fresh = claim_result(world["principal"], world["job"].pk, data)
        row.refresh_from_db()
        assert (fresh, row.state, row.reported_at) == (True, "needs_review", at)
        freeze(patch, at + EDGE)
        replay, fresh = claim_result(world["principal"], row.pk, data)
        assert (fresh, replay.pk, replay.reported_at) == (False, row.pk, at)


def telemetry(invoke, case, patch):
    end = case.bounds[1]
    freeze(patch, end - timedelta(minutes=10))
    world = leased_printer(f"d04-telemetry-{case.name}")
    for progress, at in enumerate(edges(case), start=10):
        freeze(patch, at)
        row = invoke(world["principal"], world["job"].pk, {
            "external_job_id": world["job"].external_job_id, "telemetry_state": "running",
            "progress_percent": progress,
        })
        row.refresh_from_db()
        assert (row.state, row.telemetry_state, row.progress_percent, row.telemetry_at) == (
            "awaiting", "running", progress, at)


CASES = {
    key(module, name): callable_case(key(module, name), proof)
    for module, name, proof in (
        ("devices.services_printer_apply", "_apply", apply_result),
        ("devices.services_printer_reports", "telemetry", telemetry),
    )
}
# Exercise the timestamp writers through the commands that establish their lock and replay context.
CASES[key("devices.services_integration_reports", "_attach_admitted")] = attach
CASES[key("devices.services_printer_reports", "_write_claim")] = claim
# Enrollment makes HTTP requests after creating the tenant and granting authority.
TRANSACTIONAL_CASES = set(CASES)
