"""The order dues a refund case is about.

Order dues are append-only and stay linked to the case they were opened on. When a late refund closes
that case and the rest opens as a new one (`services_refund_cases`), the closed case lists the dues that
left it (`moved_due_ids`) and the new one the dues it received (`due_ids`). Everything that reads a
case's places reads them here.
"""

from django.apps import apps


def _own(case):
    manager = getattr(case, "event_order_dues", None)  # absent when the events app is not installed
    return list(manager.all()) if manager is not None else []


def case_dues(case, among=()):
    """`among`: cases already loaded with their dues, so the ones received need no query."""
    snapshot = getattr(case, "policy_snapshot", None) or {}
    moved = set(snapshot.get("moved_due_ids") or ())
    dues = _own(case)
    # An id that did not travel to this server is kept as text and names nothing.
    wanted = {pk for pk in snapshot.get("due_ids") or () if isinstance(pk, int)}
    if wanted:
        found = {due.pk: due for other in among for due in _own(other) if due.pk in wanted}
        if wanted - set(found) and apps.is_installed("apps.events"):
            rows = apps.get_model("events", "EventOrderDue").objects.filter(
                pk__in=wanted - set(found), refund_case__payment_id=case.payment_id)
            found.update({due.pk: due for due in rows})
        dues += [found[pk] for pk in sorted(found)]
    return [due for due in dues if getattr(due, "pk", None) not in moved]
