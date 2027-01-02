"""One direct loan or its photo follows the loan's own unit limit (decision 2301).

Direct loans are hidden from staff limited to another unit everywhere they are listed, so the record and the photo
of one loan answer 404 to them too, like a missing one. Reviewed loans are area work (decision 963) and stay open.
"""
from django.http import Http404

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import is_narrowed, require_user_in_scope

from .models import HardwareRequest, PublicToolLoan
from .models_replay import ReplayCommand
from .return_models import RequesterAccountability, ReturnEvent


def require_loan_in_scope(actor, hardware_request, action):
    """Http404 when `hardware_request` is a direct loan of a borrower outside the actor's unit."""
    if not is_narrowed(actor, hardware_request.makerspace_id, action):
        return
    _require_borrowers(actor, hardware_request.makerspace_id, [hardware_request.pk], action)


def require_photo_in_scope(actor, photo):
    """Http404 for the photo of another unit's direct loan, and for somebody else's photo no loan uses yet."""
    action = rbac.Action.UPLOAD_EVIDENCE
    if not is_narrowed(actor, photo.makerspace_id, action):
        return
    linked = linked_request_ids(photo)
    if linked:
        _require_borrowers(actor, photo.makerspace_id, linked, action)
    elif photo.uploaded_by_id != actor.pk:
        raise Http404()


def linked_request_ids(photo):
    """Every loan whose handover, return or damage record uses `photo`, a kiosk command included."""
    ids = set(HardwareRequest.objects.filter(issue_evidence_id=photo.pk).values_list("pk", flat=True))
    ids.update(ReturnEvent.objects.filter(evidence_id=photo.pk).values_list("request_id", flat=True))
    ids.update(PublicToolLoan.objects.filter(return_evidence_id=photo.pk).values_list("request_id", flat=True))
    ids.update(RequesterAccountability.objects.filter(evidence_photo_id=photo.pk).values_list("request_id", flat=True))
    for row in ReplayCommand.objects.filter(evidence_id=photo.pk).values_list(
            "subject_request_id", "result_request_id", "subject_loan__request_id", "result_loan__request_id"):
        ids.update(row)
    ids.discard(None)
    return ids


def borrowers_of(request_ids):
    """The borrowers of the direct loans among `request_ids`; a reviewed loan adds nobody."""
    return set(PublicToolLoan.objects.filter(request_id__in=request_ids).values_list("requester_id", flat=True))


def _require_borrowers(actor, makerspace_id, request_ids, action):
    for user_id in borrowers_of(request_ids):
        require_user_in_scope(actor, makerspace_id, user_id, action)
