"""Round 25 (lane e, `r25e`): reviewed N/A rows, each premise re-derived from source by `premise_holds()` on every run.

1. Core `staff_admin` (decision 1028). The registry marks `staff_admin` `is_core=True`, `core_module_keys()` carries it, and
   `uninstall_module` refuses every core key ("... is a core module and cannot be uninstalled."), so the module has no state
   in which it is off and a reader of it has no on/off behaviour to prove: running the line in the one phase that exists only
   shows that the line runs (decision 1028 rejects that as a proof). Seven rows read it by a literal `require_module(...,
   "staff_admin")`; lane c's cases that only ran them (`r25c_move_inventory`, `r25c_linked_use`, `r25c_linked_use_locked`,
   `r25c_warranty_enforce`, `r25c_warranty_locked`, `r25c_warranty_view`) are removed from `r25_c_machines_census_D13.py`.
2. `event_reimbursements/tasks.py::sweep_admitted` l73 (`events`). It is called from exactly one place, `sweep_one`, as
   `return sweep_admitted(...)` AFTER `admit_capabilities(seed, "staged_forms.transactions.command", ...)`; that command's
   capability tuple names the `events` module, so with the module off the admission refuses (and no grant is published, which
   `sweep_admitted`'s own `require_admitted` needs) before the function is entered. Line 73 is the under-lock re-check of a
   module the caller's admission already required, so it cannot read an off operand.

3. `separability/equipment_context_bridge.py::preauthorize_staff` (final integration). D07-DEFECTS-2 added a `require_module(maker,
   "events"|"bookings")` INSIDE the refusal branch (l125 / l136), which runs exactly while `can` answered False, the module off
   included: that read is a real on/off reader and is PROVED by `tests/separability/test_preauthorize_staff_switch_final.py`
   (403 on, the typed switch 404 off). The r18 cases cannot credit it (their on phase never enters the refusal branch, so the
   framework reports the line unexecuted). The reads AFTER the branch (l127 / l138) run only when `can` returned True, which needs
   the module on, so their operand is never off when they execute; `premise_holds` re-derives that order and that the proving
   test file still exists.
"""
import ast

from tests.census.reader_keys_census_D13 import BACKEND

CORE_ROWS = (
    ('apps/procurement/views_move.py', 'ToBuyMoveToInventoryView.post', 62, 'require_module(item.makerspace, "staff_admin")'),
    ('apps/inventory/equipment_use_service.py', 'linked_use', 80, 'require_module(maker, "staff_admin")'),
    ('apps/inventory/equipment_use_service.py', '_linked_use', 119, 'require_module_locked(maker, "staff_admin")'),
    ('apps/warranty/services.py', '_locked_host', 38, 'require_module(makerspace_id, "staff_admin")'),
    ('apps/warranty/views.py', 'AssetWarrantyView._asset', 31, 'require_module(asset.makerspace_id, "staff_admin")'),
    ('apps/boxes/api_views_external.py', 'ExternalQrAssignView.post', 63, 'require_module(makerspace, "staff_admin")'),
)
WARRANTY = 'apps/warranty/access.py'
BRIDGE = 'apps/separability/equipment_context_bridge.py'
BRIDGE_TEST = 'tests/separability/test_preauthorize_staff_switch_final.py'
CORE_REASON = ('NA: `staff_admin` is a core module (registry `is_core=True`, `uninstall_module` refuses it), so it has no off '
               'state and the reader has no on/off behaviour to observe (checked by premise_holds)')


def _text(path):
    return (BACKEND / path).read_text(encoding='utf-8')


def _function(path, name):
    node = ast.parse(_text(path))
    for part in name.split('.'):
        node = next(n for n in ast.walk(node) if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name == part and n is not node)
    return node


def _core_holds():
    from apps.makerspaces.module_registry import BY_KEY, core_module_keys
    if 'staff_admin' not in core_module_keys() or not BY_KEY['staff_admin'].is_core:
        return False
    if 'is a core module and cannot be uninstalled.' not in _text('apps/makerspaces/module_install.py'):
        return False
    for path, _function_name, line, text in CORE_ROWS:
        if text not in _text(path).splitlines()[line - 1]:
            return False
    helper = ast.unparse(_function(WARRANTY, 'action_and_module_for_warranty'))
    enforce = ast.unparse(_function(WARRANTY, 'enforce'))
    return ("return (rbac.Action.EDIT_INVENTORY, 'staff_admin')" in helper
            and 'require_module(warranty.makerspace_id, module)' in enforce)


def _bridge_holds():
    staff = ast.unparse(_function(BRIDGE, 'preauthorize_staff'))
    for key, authority in (('events', 'event_authority.can(actor, registration.event, event_permissions.MANAGE_REGISTRATIONS)'),
                           ('bookings', 'booking_authority.can(actor, booking.space, booking_permissions.MANAGE_RESERVATIONS)')):
        branch = staff.find('if not ' + authority)
        inside = staff.find("require_module(maker, '%s')" % key, branch)
        refusal = staff.find('deny_local(actor, maker.pk)', inside)
        after = staff.find("require_module(maker, '%s')" % key, refusal)
        if not 0 <= branch < inside < refusal < after:
            return False  # the read after the refusal branch no longer follows the authority check
    events = ast.unparse(_function('apps/events/event_authority.py', 'can_manage_grants'))
    booking_can = ast.unparse(_function('apps/bookings/booking_authority.py', 'can'))
    servable = ast.unparse(_function('apps/bookings/booking_authority.py', '_servable'))
    return ("module_enabled(event.makerspace, 'events')" in events and 'not _servable(space)' in booking_can
            and "module_enabled(space.makerspace, 'bookings')" in servable and (BACKEND / BRIDGE_TEST).is_file())


SWEEP = 'apps/event_reimbursements/tasks.py'
BRIDGE_REASON = ('NA: l125/l136 (inside the refusal branch) are proved on/off by tests/separability/test_preauthorize_staff_switch_final.py; '
                 'l127/l138 run only after `can` returned True, which needs the module on (checked by premise_holds)')
SWEEP_REASON = ('NA: the only caller `sweep_one` admits `staged_forms.transactions.command` (which requires `events`) before it '
                'enters `sweep_admitted`, so line 73 re-checks under the lock a module that is already known on '
                '(checked by premise_holds)')


def _sweep_holds():
    from apps.events.services_capabilities import COMMAND_CAPABILITIES
    if 'events' not in COMMAND_CAPABILITIES['staged_forms.transactions.command']:
        return False
    entry = ast.unparse(_function(SWEEP, 'sweep_one'))
    admit = entry.find("admit_capabilities(seed, 'staged_forms.transactions.command'")
    call = entry.find('return sweep_admitted(')
    if not 0 <= admit < call or "require_module_locked(event.makerspace_id, 'events')" not in ast.unparse(_function(SWEEP, 'sweep_admitted')):
        return False
    if 'require_admitted(event_id=seed.pk, tenant_id=seed.makerspace_id)' not in ast.unparse(_function(SWEEP, 'sweep_admitted')):
        return False
    callers = 0
    for path in (BACKEND / 'apps').rglob('*.py'):
        text = path.read_text(encoding='utf-8', errors='replace')
        callers += text.count('sweep_admitted(') - text.count('def sweep_admitted(')
    return callers == 1


def premise_holds():
    return _core_holds() and _bridge_holds() and _sweep_holds()


def na_proofs():
    proofs = {(path, function, 'staff_admin'): CORE_REASON for path, function, _, _ in CORE_ROWS}
    proofs[(WARRANTY, 'enforce', 'staff_admin')] = CORE_REASON
    proofs[(BRIDGE, 'preauthorize_staff', 'events')] = BRIDGE_REASON
    proofs[(BRIDGE, 'preauthorize_staff', 'bookings')] = BRIDGE_REASON
    proofs[(SWEEP, 'sweep_admitted', 'events')] = SWEEP_REASON
    return proofs
