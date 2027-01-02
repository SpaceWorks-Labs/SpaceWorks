"""Round 26, lane f: two switch reads that an equivalent read of the SAME key always answers before, reviewed N/A.

Both lines sit inside `with write_boundary(target, ..., command=<literal>):`. `write_boundary` runs `admit_capabilities`
(`COMMAND_CAPABILITIES[command]` through `admit_declared`) BEFORE it enters the body, and that table declares the very
switch the line reads, unconditionally (a bare entry: no `?condition`, no `@` evaluator):

* `booking_decision_service._create_once` line 137 `require_module_locked(maker, "bookings")` -- the command declares
  `bookings`, `authorized_event` (first statement) also calls `require_module(makerspace, "bookings")`, and
  `admit_declared` evaluates a dotless key as `require_module(target.makerspace, key)` on the event's makerspace (the event
  was resolved inside `maker`). Line 137 is the under-lock re-check of that read: with `bookings` off the body is never
  entered, so there is no state in which line 137 is the read that decides.
* `machine_booking_links.link_machine_booking` line 86 `require_feature(space, MACHINE_TIME_BOOKING_FEATURE)` -- the command declares
  `machines.time_booking` (evaluated as `feature_gates.require_feature(event, key)` on the event's makerspace) and
  `admit_declared` calls the `revalidate` closure first, whose line 58 reads the same feature on the booking's space
  (the booking was filtered into `maker`). Line 86 is the re-check under the lock; line 58 has its own behaviour case
  (`r25f_link_revalidate`).

`premise_holds()` re-derives every part of that from source on every run (the line, the literal command of the `with`
that holds it, the table entry, the evaluation branches, the order inside `write_boundary` and `admit_declared`, and the
tenant binding of the event and booking); a change turns the lane N/A test red, which re-opens both obligations.
"""
import ast

from tests.census.reader_keys_census_D13 import BACKEND

EVENTS = 'apps/events/'
ROWS = (
    # (path, function, line, key, text on the line, command, dependency, binding text that ties the target to `maker`)
    (EVENTS + 'booking_decision_service.py', '_create_once', 137, 'bookings', 'require_module_locked(maker, "bookings")',
     'booking_decision_service._create_once', 'bookings',
     ('    event = authorized_event(actor, maker, event_id)', '        maker = Makerspace.objects.get(pk=maker.pk)')),
    (EVENTS + 'machine_booking_links.py', 'link_machine_booking', 86, 'feature:machines.time_booking',
     'require_feature(space, MACHINE_TIME_BOOKING_FEATURE)', 'machine_booking_links.link_machine_booking', 'machines.time_booking',
     ('    event = authorized_workshop_event(actor, maker, event_id)',
      'pk=booking_id, space__makerspace_id=maker.pk).first()')),
)
RULES = (
    '    if revalidate is not None:\n        revalidate(target)\n    for key in dependencies:',
    '        elif "." not in key:\n            require_module(target.makerspace, key)\n        else:\n'
    '            from .feature_gates import require_feature\n            require_feature(target, key)',
)
REASON = ('NA: the key is declared unconditionally by COMMAND_CAPABILITIES[command] and read by admit_declared (and by the '
          'revalidate closure or authorized_event) inside write_boundary BEFORE the body runs, on the same makerspace; this '
          'line is only the under-lock re-check, so it never decides (checked by premise_holds)')


def _text(path):
    return (BACKEND / path).read_text(encoding='utf-8')


def _command(path, function, line):
    """The literal `command=` of the `with write_boundary(...)` whose BODY holds `line`, else None."""
    tree = ast.parse(_text(path))
    owner = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == function), None)
    for node in ast.walk(owner) if owner else ():
        if isinstance(node, ast.With) and node.body[0].lineno <= line <= (node.end_lineno or 0):
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and getattr(call.func, 'id', None) == 'write_boundary':
                    return next((k.value.value for k in call.keywords if k.arg == 'command'
                                 and isinstance(k.value, ast.Constant)), None)
    return None


def premise_holds():
    from apps.events.services_capabilities import COMMAND_CAPABILITIES
    rules, boundary = _text(EVENTS + 'services_capability_rules.py'), _text(EVENTS + 'services_write_boundary.py')
    access = _text(EVENTS + 'booking_decision_access.py')
    if not all(rule in rules for rule in RULES):
        return False
    gates = _text(EVENTS + 'feature_gates.py')
    if 'if not feature_enabled(event.makerspace, key):' not in gates:
        return False
    admit = ('    admit_capabilities(target, command, revalidate=revalidate, paid_order_id=paid_order_id, actor=actor, '
             'context=capability_context)\n')
    if boundary.count(admit) < 1 or boundary.index(admit) > boundary.index('    with ExitStack() as stack:'):
        return False
    if ('    require_module(makerspace, "bookings")\n' not in access
            or 'get_object_or_404(Event.objects.filter(makerspace_id=makerspace.pk)' not in access):
        return False
    for path, function, line, _key, text, command, dependency, bindings in ROWS:
        source = _text(path)
        if text not in source.splitlines()[line - 1] or _command(path, function, line) != command:
            return False
        if dependency not in COMMAND_CAPABILITIES.get(command, ()) or not all(binding in source for binding in bindings):
            return False
    links = _text(EVENTS + 'machine_booking_links.py')
    from apps.makerspaces.constants import MACHINE_TIME_BOOKING_FEATURE
    return (MACHINE_TIME_BOOKING_FEATURE == 'machines.time_booking'
            and '        require_feature(selected.space, MACHINE_TIME_BOOKING_FEATURE)' in links)


def na_proofs():
    return {(path, function, key): REASON for path, function, _line, key, *_ in ROWS}
