"""A start that was pressed before the last stop, but arrives after it, is refused (decision 2411).

The screen sends ``after_stop``: the id of the machine's last stop as it was when the screen was drawn, or null when
it knew none. Under the tenant lock, which also orders every new command, a start is refused when a newer stop is
stored. A client that does not send the field is not checked. A stop itself never asks this: it cannot be delayed
or refused by it. A stop counts once it is stored, whether or not the machine has carried it out.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.devices.models import AdapterCommand, PrinterJob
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
    return _stops(makerspace_id, machine_id, binding_id).order_by("-created_at", "-id").first()


def _stops(makerspace_id, machine_id, binding_id):
    target = {"binding__machine_id": machine_id} if machine_id is not None else {"binding_id": binding_id}
    return AdapterCommand.objects.filter(STOPS, makerspace_id=makerspace_id, **target)


#: The longest the screens point at a stop. They stop earlier, once a start was carried out after it. A fault that
#: lasts is what a tag-out is for.
SHOWN_FOR = timedelta(hours=24)

STARTS = Q(capability="control", command="resume") | Q(capability="control", command="power", params__on=True)


def _started_since(makerspace_id, machine_id, binding_id, since):
    """Whether the machine was really started after ``since``: a start the adapter confirmed, or a confirmed job."""
    target = {"binding__machine_id": machine_id} if machine_id is not None else {"binding_id": binding_id}
    if AdapterCommand.objects.filter(STARTS, makerspace_id=makerspace_id, created_at__gt=since,
                                     status=AdapterCommand.Status.SUCCEEDED, **target).exists():
        return True
    return machine_id is not None and PrinterJob.objects.filter(
        makerspace_id=makerspace_id, machine_id=machine_id, command__acknowledged_at__gt=since).exists()


def _tagged_out_since(machine_id):
    from apps.devices.tagout_hold import open_since

    return open_since(machine_id)


def stop_note(actor, makerspace_id, *, machine_id, binding_id=None):
    """What a screen is told about the last stop: ``last_stop_id`` for ``after_stop``, and the stop to point at.

    That is the newest stop somebody else (or the system) made in the last 24 hours, so the reader's own later stop does
    not hide it, and otherwise their own, until a start was carried out after it. The age is counted here: no browser
    clock takes part. ``tagged_out_since`` tells the screen not to offer a start at all.
    """
    newest = last_stop(makerspace_id, machine_id=machine_id, binding_id=binding_id)
    note = {"last_stop_id": None if newest is None else str(newest.pk),
            "last_stop_at": None, "last_stop_age_seconds": None, "last_stop_before_yours": False,
            "tagged_out_since": _tagged_out_since(machine_id)}
    now = timezone.now()
    if newest is None or newest.created_at < now - SHOWN_FOR:
        return note
    shown = newest
    if actor is not None and newest.created_by_id == actor.pk:
        others = _stops(makerspace_id, machine_id, binding_id).filter(created_at__gte=now - SHOWN_FOR).exclude(
            created_by_id=actor.pk).order_by("-created_at", "-id").first()
        shown = others or newest
    if _started_since(makerspace_id, machine_id, binding_id, shown.created_at):
        if shown is newest or _started_since(makerspace_id, machine_id, binding_id, newest.created_at):
            return note
        shown = newest  # the older one is settled; the reader's own stop since that start still stands
    note.update(last_stop_at=shown.created_at, last_stop_before_yours=shown is not newest,
                last_stop_age_seconds=max(0, int((now - shown.created_at).total_seconds())))
    return note


def refuse_stale_start(actor, makerspace_id, after_stop, *, machine_id, binding_id=None):
    """Every start asks this under the tenant lock: 409 ``machine_tagged_out`` for a tagged-out machine, and
    409 ``machine_stopped`` when a stop is stored that the screen did not know."""
    from apps.devices.tagout_hold import refuse_tagged_out

    refuse_tagged_out(machine_id)
    if after_stop is NOT_SENT:
        return
    stop = last_stop(makerspace_id, machine_id=machine_id, binding_id=binding_id)
    if stop is None or str(stop.pk) == str(after_stop):
        return
    extra = {}
    if stop.created_by_id is None:
        extra["automatic"] = "true"
    elif _may_read_who(actor, makerspace_id):
        from apps.makerspaces.colleague_names import staff_name  # decision 2375: "A colleague" to who may not know

        extra["stopped_by"] = staff_name(
            {"actor": actor}, makerspace_id, (rbac.Action.MANAGE_DEVICES, rbac.Action.MANAGE_MACHINES), stop.created_by,
            stop.created_by.get_full_name() or stop.created_by.get_username())
    raise AdapterError("machine_stopped", gettext(
        "The machine was stopped after this screen was loaded. Look at the machine, then start it again."),
        status_code=409, **extra)


def _may_read_who(actor, makerspace_id):
    """Only who reads the audit log's rows about devices (the whole space) is told who it was at all."""
    from apps.audit.member_scope import reads_whole_space

    return reads_whole_space(actor, makerspace_id)
