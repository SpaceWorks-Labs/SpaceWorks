"""A start that was pressed before the last stop, but arrives after it, is refused (decision 2411).

The screen sends ``after_stop``: the id of the machine's last stop as it was when the screen was drawn, or null when
it knew none. Under the tenant lock, which also orders every new command, a start is refused when a newer stop is
stored. A client that does not send the field is not checked. A stop itself never asks this: it cannot be delayed
or refused by it. A stop counts once it is stored, whether or not the machine has carried it out.
"""
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.devices.models import AdapterCommand
from apps.devices.services_adapter_core import AdapterError

#: The request had no ``after_stop``, which is not the same as null ("I knew of no stop").
NOT_SENT = object()

#: ``stop_commands.is_stop`` as a query, without the pointer stops: those move no machine.
STOPS = (Q(capability="control", command__in=("pause", "cancel"))
         | Q(capability="control", command="power", params__on=False)
         | Q(capability="job.dispatch", command="cancel_job"))


def is_start(capability, command, params):
    """The commands that make a machine run: resume and power on. A job sent to a machine is a start of its own."""
    return capability == "control" and (command == "resume" or (command == "power" and params.get("on") is not False))


def last_stop(makerspace_id, *, machine_id, binding_id=None):
    """The newest stored stop of the machine (of the binding when it has no machine), by any adapter, or None."""
    if machine_id is None and binding_id is None:
        return None
    target = {"binding__machine_id": machine_id} if machine_id is not None else {"binding_id": binding_id}
    return AdapterCommand.objects.filter(STOPS, makerspace_id=makerspace_id, **target).order_by(
        "-created_at", "-id").first()


def last_stop_id(makerspace_id, *, machine_id, binding_id=None):
    stop = last_stop(makerspace_id, machine_id=machine_id, binding_id=binding_id)
    return None if stop is None else str(stop.pk)


def refuse_stale_start(actor, makerspace_id, after_stop, *, machine_id, binding_id=None):
    """409 ``machine_stopped`` when a stop is stored that the screen did not know. Call under the tenant lock."""
    if after_stop is NOT_SENT:
        return
    stop = last_stop(makerspace_id, machine_id=machine_id, binding_id=binding_id)
    if stop is None or str(stop.pk) == str(after_stop):
        return
    extra = {}
    if stop.created_by_id is None:
        extra["automatic"] = "true"
    elif _may_read_who(actor, makerspace_id, stop.created_by_id):
        extra["stopped_by"] = stop.created_by.get_full_name() or stop.created_by.get_username()
    raise AdapterError("machine_stopped", gettext(
        "The machine was stopped after this screen was loaded. Look at the machine, then start it again."),
        status_code=409, **extra)


def _may_read_who(actor, makerspace_id, user_id):
    """The audit log's rule: the reader reads it, unconfined to a member unit, and may know this colleague."""
    from apps.audit.member_scope import known_actors, member_scope_q

    return (rbac.can(actor, rbac.Action.VIEW_AUDIT, makerspace_id)
            and member_scope_q(actor, makerspace_id) is None
            and known_actors({"actor": actor}, makerspace_id).knows_staff(user_id))
