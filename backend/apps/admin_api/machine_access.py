from rest_framework.exceptions import NotFound

from apps.accounts import rbac
from apps.accounts.rbac import Action
from apps.admin_api.permissions import deny_local
from apps.machines.access import scope_machines_for_actor
from apps.machines.models import Machine, MachineDocument
from apps.makerspaces.guards import require_module


def _machines_module_first(space_id):
    # 448/622: a module that is off answers its SurfaceOff 404 ahead of any 403.
    require_module(space_id, 'machines')


def refuse_without_machine_authority(user, machine, *, before=_machines_module_first):
    """A scoped-lookup miss on a machine that exists: 403 for staff without MANAGE_MACHINES (593(1), 744).

    Staff standing in the machine's space but no ``manage_machines`` answers 403 after the module gate, through
    ``deny_local``; members, borrowers and actors with no standing keep the 404. A holder of ``manage_machines``
    whose role links exclude this machine keeps the 404 ("an object outside the actor's reach does not exist",
    481/494/520), as do foreign tenants. Raises nothing when the actor holds the action.
    """
    if not rbac.can(user, Action.MANAGE_MACHINES, machine.makerspace_id):
        deny_local(user, machine.makerspace_id, before=before)


def resolve_machine(user, pk, *, before=_machines_module_first):
    base = Machine.objects.select_related('makerspace', 'machine_type', 'warranty').all()
    row = scope_machines_for_actor(user, base).filter(pk=pk).first()
    if row is not None:
        return row
    hidden = base.filter(pk=pk).first()
    if hidden is not None:
        refuse_without_machine_authority(user, hidden, before=before)
    raise NotFound()  # bare: a missing id must read exactly like a foreign one (existence oracle, GAP-MACH2)


def refuse_if_retired(machine):
    """Decision 1136(a)/1190: every machine writer refuses a retired machine with the one typed 409."""
    from apps.machines.services import _retired
    _retired(machine)


def resolve_machine_document(user, pk):
    machines = scope_machines_for_actor(user, Machine.objects.all())
    documents = MachineDocument.objects.select_related(
        'machine',
        'machine__makerspace',
        'machine__machine_type',
    )
    row = documents.filter(machine__in=machines, pk=pk).first()
    if row is not None:
        return row
    hidden = documents.filter(pk=pk).first()
    if hidden is not None:
        refuse_without_machine_authority(user, hidden.machine)
    raise NotFound()  # bare, same body as the concealed foreign case
