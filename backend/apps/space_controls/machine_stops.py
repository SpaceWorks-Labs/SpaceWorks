"""A machine can always be stopped, whatever state its space is in (decision 2328).

Paused, read-only and being copied for a backup are states of the records. A machine that runs is a danger to people,
so a pause, cancel, power off or "light off" passes the write guard in each of them, and the adapter may fetch and
confirm it. Nothing else passes: ``refuse_a_start`` and ``only_stops`` ask the ordinary rules again. The person still
needs the same permission and machine scope as always, and the usual audit row is written.

A space that is frozen for a move to another server stays closed: its copy is made once, and a row written after it
would be lost. The screen then tells the person to go to the machine.
"""
import json
from contextlib import contextmanager, nullcontext

from apps.devices.stop_commands import is_stop
from apps.space_controls import write_policy

#: The adapter's own two routes: which command it gets is decided in ``lease`` (``only_stops``).
BRIDGE_ROUTES = frozenset({"device-adapter-command-lease", "device-adapter-command-ack"})
CLEAR_ROUTE, INDICATE_ROUTE, COMMAND_ROUTE = "admin-shelf-clear", "admin-adapter-indicate", "admin-adapter-binding-command"


def http_context(request, view_name):
    """The write context of one unsafe request, inside ``write_policy.http_context``."""
    return stops_context() if _may_stop(request, view_name) else nullcontext()


def _may_stop(request, view_name):
    if request.method != "POST":
        return False
    if view_name in BRIDGE_ROUTES or view_name == CLEAR_ROUTE:
        return True
    if view_name not in (INDICATE_ROUTE, COMMAND_ROUTE) or request.content_type != "application/json":
        return False
    try:
        body = json.loads(request.body)
    except Exception:  # unreadable, too large or not JSON: the ordinary rules, and the view's own answer
        return False
    if not isinstance(body, dict):
        return False
    if view_name == INDICATE_ROUTE:
        return body.get("mode") == "clear"
    params = body.get("params")
    return is_stop(body.get("capability"), body.get("command"), params if isinstance(params, dict) else {})


@contextmanager
def stops_context():
    from apps.makerspaces.servability import admitting_paused

    with write_policy.permitted(write_policy.BOTH | {write_policy.MACHINE_STOP}), admitting_paused():
        yield


def _under_ordinary_rules(makerspace_id):
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    with write_policy.without_permits():
        assert_write_allowed(makerspace_id)


def refuse_a_start(makerspace_id, capability, command, params):
    """Raise the ordinary refusal when anything but a stop arrives in a request that was let in as a stop."""
    if write_policy.machine_stop_permitted() and not is_stop(capability, command, params):
        _under_ordinary_rules(makerspace_id)


def only_stops(makerspace_id):
    """Whether this space is closed for everything but stops at the moment."""
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

    if not write_policy.machine_stop_permitted():
        return False
    try:
        _under_ordinary_rules(makerspace_id)
    except SourceMigrationGateClosed:
        return True
    return False
