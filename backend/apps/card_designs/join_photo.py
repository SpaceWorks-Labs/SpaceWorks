"""JOIN-D: a join photo that arrives AFTER the card exists (request-first joins, a form finished after acceptance).

The join form's photo rides inside the request's encrypted answers (`membership_join_fields`, with the applicant's own
consent, never a copy of the account profile photo made behind their back). It reaches the card when the card is
issued (`apply_join_photo`, called from `member_card_services.issue_card`). In the join orders where the form is
completed or the membership activated AFTER the card was issued, nothing would call it again -- these two subscribers
to the join contract (`makerspaces/join_contract.py`) do. Both are idempotent: an applied photo is flagged, a card that
already has a photo is never replaced, and a card that does not exist yet simply waits for its issue.

With `cards.photo_approval` on the applied photo is pending like any holder-supplied photo (`finalize_photo` with no
actor is the applicant).
"""
import logging

logger = logging.getLogger(__name__)


def _apply(membership_id, makerspace_id):
    from apps.makerspaces.membership_join_fields import apply_join_photo_for_membership
    return apply_join_photo_for_membership(membership_id, makerspace_id)


def on_form_completed(request):
    """The applicant finished the form: give an already-issued card the photo they attached."""
    from apps.makerspaces.models import MakerspaceMembership
    membership_id = MakerspaceMembership.objects.filter(
        makerspace_id=request.makerspace_id, user_id=request.user_id).values_list("pk", flat=True).first()
    return _apply(membership_id, request.makerspace_id) if membership_id else False


def on_membership_activated(membership):
    return _apply(membership.pk, membership.makerspace_id)


def subscribe():
    from apps.makerspaces import join_contract
    join_contract.subscribe(join_contract.HOOK_FORM_COMPLETED, on_form_completed)
    join_contract.subscribe(join_contract.HOOK_MEMBERSHIP_ACTIVATED, on_membership_activated)
