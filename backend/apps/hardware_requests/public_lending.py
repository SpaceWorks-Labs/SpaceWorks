"""Who may ask a space about borrowing: anybody where it lends in public, otherwise people with a tie to it."""
from apps.makerspaces.space_relation_rows import hide_unless_offered

from .models import HardwareRequest
from .models_loans import LoanWaitlistEntry


def lends_in_public(space):
    """The catalogue is on the public site, so somebody without any tie may be about to borrow for the first time."""
    from apps.makerspaces.platform import feature_enabled, module_enabled

    return (space.public_site_enabled and space.public_inventory_enabled
            and module_enabled(space, "public_inventory") and module_enabled(space, "request_workflow")
            and feature_enabled(space, "loans.enabled"))


def hide_unless_lending(user, makerspace_id):
    """404 for a stranger, except where the space lends in public: it is no secret, and its history starts empty.

    A merged account still reads the loans of the account it took over (``scope_personal_borrowing``).
    """
    from apps.accounts.staff_identity import actor_ids_for
    hide_unless_offered(user, makerspace_id, lends_in_public,
                        LoanWaitlistEntry.objects.filter(user=user, makerspace_id=makerspace_id),
                        HardwareRequest.objects.filter(requester_id__in=actor_ids_for(user), makerspace_id=makerspace_id))
