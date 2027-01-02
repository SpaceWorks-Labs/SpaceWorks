"""Tell the machine's managers that a printer result could not be applied and waits for review."""

from django.utils.translation import gettext

from apps.accounts import rbac
from apps.integrations.notification_links import local_link
from apps.machines.access import can_manage_machine
from apps.notifications.emit import emit_notification
from config.locale_resolution import override_for


def _may_settle(user, space_id, machine):
    """The same people `printer_access.authorize_staff` lets apply the result."""
    if not rbac.can(user, rbac.Action.MANAGE_DEVICES, space_id):
        return False
    return (can_manage_machine(user, machine) if machine is not None
            else rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, space_id))


def notify_parked(makerspace, job):
    machine = job.machine
    tail = f"machines/{machine.machine_type_id}/settings" if machine is not None else "machines"
    with override_for(makerspace=makerspace):
        emit_notification(
            makerspace, level="warning", event="devices.printer_result_needs_review",
            title=gettext("%(machine)s: a print result needs review") % {"machine": job.machine_name},
            body=gettext("The reported result could not be applied, so the job is still open. "
                         "Review it in the printer settings of this machine type."),
            url_path=local_link(makerspace, "admin", tail),
            readers=lambda user: _may_settle(user, makerspace.pk, machine), family="devices",
        )
