"""Where the join flow feeds the durable answers (decision 7), and the join-contract subscriptions.

The copy is best-effort by design: a durable-answers failure is logged and never undoes an activation, a renewal or a
form completion (the per-request snapshot is the audit record and stays authoritative). `record_answers` runs in its own
savepoint, so a failure here cannot poison the caller's transaction.
"""
import logging

from django.db import transaction

from apps.audit.services import record
from apps.member_answers import store

logger = logging.getLogger(__name__)


def copy_request_answers(membership, request, *, source, actor=None):
    """Copy the request snapshot onto the membership; returns the changed keys ([] on failure or while off)."""
    try:
        with transaction.atomic():
            return store.record_from_request(membership, request, source=source, actor=actor)
    except Exception as exc:  # noqa: BLE001 -- see the module docstring
        logger.warning("member_answers_copy_failed", extra={"membership_id": membership.pk, "source": source})
        try:
            with transaction.atomic():
                record(actor, "membership.answers_copy_failed", makerspace=membership.makerspace, target=membership,
                       meta={"source": source, "error_class": type(exc).__name__})
        except Exception:
            logger.warning("member_answers_copy_failure_audit_failed", extra={"membership_id": membership.pk})
        return []


def on_form_completed(request):
    """join_contract hook: a request's form was completed. The membership may not exist yet (request-first admits
    the person after the form); then activation does the copy."""
    from apps.makerspaces.models import MakerspaceMembership
    membership = (MakerspaceMembership.objects.filter(makerspace_id=request.makerspace_id, user_id=request.user_id,
                                                      status="active").select_related("makerspace").first()
                  if request.user_id else None)
    return copy_request_answers(membership, request, source="request") if membership is not None else []


def on_membership_activated(membership):
    """join_contract hook: a membership became active -- copy the application that admitted them."""
    return copy_request_answers(membership, store.admission_request(membership), source="request")


def subscribe():
    """Attach to Lane A's `apps.makerspaces.join_contract` hooks (called from `AppConfig.ready`)."""
    from apps.makerspaces import join_contract
    join_contract.subscribe(join_contract.HOOK_FORM_COMPLETED, on_form_completed)
    join_contract.subscribe(join_contract.HOOK_MEMBERSHIP_ACTIVATED, on_membership_activated)
