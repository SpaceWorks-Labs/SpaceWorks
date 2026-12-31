"""What was recorded while a queued return waited, so staff can tell the same return from another one."""
from apps.accounts.pii_presentation import MASK, pii_visible
from apps.audit.models import AuditLog
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.replay_meanwhile import returns_meanwhile
from apps.hardware_requests.replay_recovery_policy import subject_context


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


def recorded_meanwhile(command, context, staff_display):
    """`[{"recorded_at", "quantity", "recorded_by"}]`; the borrower's own return is named like the borrower is."""
    if command.failure_code != "return_recorded_meanwhile":
        return []
    request_id, loan_id = subject_context(command)
    if loan_id is not None:
        from apps.hardware_requests.models import PublicToolLoan
        request_id = PublicToolLoan.objects.filter(
            makerspace_id=command.makerspace_id, pk=loan_id).values_list("request_id", flat=True).first()
    events = list(returns_meanwhile(command, request_id).select_related("actor", "request"))
    units = _units(command.makerspace_id, [event.pk for event in events])
    viewer = context["request"].user
    rows = []
    for event in events:
        if event.actor_id != event.request.requester_id:
            name = staff_display(command, event.actor)
        else:
            name = requester_label(event.request) if pii_visible(viewer, command.makerspace_id) else MASK
        rows.append({"recorded_at": event.created_at, "quantity": units.get(event.pk), "recorded_by": name})
    return rows
