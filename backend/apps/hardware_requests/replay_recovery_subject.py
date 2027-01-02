"""persona-fx-lending F10: name the tool and the borrower of a failed kiosk handover, so staff can act on it.

The names come from the request or loan the failure is about (`subject_context`), inside the failure's own space;
the borrower is masked exactly as the request queue masks it for a viewer without PII visibility.
"""
from apps.accounts.pii_presentation import MASK, pii_visible
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.hardware_requests.replay_recovery_policy import subject_context


def subject_summary(command, viewer):
    """`{"borrower": str | None, "items": [str]}` for the failure's subject, or None when it has none."""
    request_id, loan_id = subject_context(command)
    if loan_id is not None:
        loan = PublicToolLoan.objects.filter(makerspace_id=command.makerspace_id, pk=loan_id).select_related(
            "request").first()
        request = loan.request if loan else None
        items = [loan.target_label] if loan else []
    elif request_id is not None:
        request = HardwareRequest.objects.filter(makerspace_id=command.makerspace_id, pk=request_id).first()
        items = []
    else:
        return None
    if request is None:
        return None
    if not items:
        items = list(request.items.order_by("product__name").values_list("product__name", flat=True))
    borrower = requester_label(request) if pii_visible(viewer, command.makerspace_id) else MASK
    return {"borrower": borrower, "items": items}
