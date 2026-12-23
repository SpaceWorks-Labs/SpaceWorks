"""Cancel an unapplied stocktake and remove a count line before Complete (persona-fx-lending F11).

Neither touches stock: a cancelled session never applies, and a removed line was only ever a count.
"""
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.audit import services as audit
from apps.operations.exceptions import OperationsInvalidTransition
from apps.operations.models import StocktakeSession
from apps.operations.services_stocktake_workflow import _locked_stocktake

CANCELLABLE = {StocktakeSession.Status.DRAFT, StocktakeSession.Status.COUNTING,
               StocktakeSession.Status.COMPLETED, StocktakeSession.Status.APPROVED}
EDITABLE = {StocktakeSession.Status.DRAFT, StocktakeSession.Status.COUNTING}


def cancel_stocktake(actor, stocktake):
    """The person who started it, or an approver (manage_makerspace), may cancel until it is applied."""
    with transaction.atomic():
        locked = _locked_stocktake(actor, stocktake)
        if locked.status not in CANCELLABLE:
            raise OperationsInvalidTransition(gettext("Only a stocktake that has not been applied can be cancelled."))
        if locked.started_by_id != actor.pk and not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, locked.makerspace_id):
            raise PermissionDenied(gettext("Only the person who started this stocktake or an approver can cancel it."))
        previous = locked.status
        locked.status = StocktakeSession.Status.CANCELLED
        locked.save(update_fields=["status"])
        audit.record(actor, "stocktake.cancelled", makerspace=locked.makerspace, target=locked,
                     meta={"previous_status": previous})
        return locked


def remove_stocktake_line(actor, stocktake, line_id):
    with transaction.atomic():
        locked = _locked_stocktake(actor, stocktake)
        if locked.status not in EDITABLE:
            raise OperationsInvalidTransition(gettext("Count lines can only be removed before the stocktake is completed."))
        line = locked.lines.filter(pk=line_id).first()
        if line is None:
            raise NotFound()
        line.delete()
        audit.record(actor, "stocktake.line_removed", makerspace=locked.makerspace, target=locked,
                     meta={"line_id": line_id})
        return locked
