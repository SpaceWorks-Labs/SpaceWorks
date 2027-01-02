"""What was recorded while a queued return waited, so staff can tell the same return from another one."""
from apps.audit.models import AuditLog
from apps.hardware_requests.replay_meanwhile import returns_meanwhile
from apps.hardware_requests.replay_recovery_policy import subject_context
from apps.hardware_requests.return_stale import returner_name


def _units(space_id, event_ids):
    """Units per return event, from its audit entry; a self-checkout return records none."""
    units = {}
    for meta in AuditLog.objects.filter(makerspace_id=space_id, meta__return_event_id__in=event_ids).values_list(
            "meta", flat=True):
        if "units" in meta:
            units[meta["return_event_id"]] = meta["units"]
        elif "items" in meta:
            units[meta["return_event_id"]] = sum(
                line["returned"] + line["damaged"] + line["missing"] for line in meta["items"])
    return units


def recorded_meanwhile(command, context):
    """`[{"recorded_at", "quantity", "recorded_by"}]`; the borrower's own return is named like the borrower is."""
    if command.failure_code != "return_recorded_meanwhile":
        return []
    request_id, loan_id = subject_context(command)
    if loan_id is not None:
        from apps.hardware_requests.models import PublicToolLoan
        request_id = PublicToolLoan.objects.filter(
            makerspace_id=command.makerspace_id, pk=loan_id).values_list("request_id", flat=True).first()
    events = list(returns_meanwhile(command, request_id).select_related("actor", "request"))
    if not events:  # the queued form was already old when it was filled in (decision 2434): show what is recorded
        events = list(returns_meanwhile(command, request_id, everything=True).select_related("actor", "request"))
    units = _units(command.makerspace_id, [event.pk for event in events])
    viewer = context["request"].user
    return [{"recorded_at": event.created_at, "quantity": units.get(event.pk),
             "recorded_by": returner_name(viewer, event)} for event in events]
