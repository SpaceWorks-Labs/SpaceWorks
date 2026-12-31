from apps.core.lock_order import lock_makerspace
from apps.accounts.account_kind_guards import require_member_account

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.accounts.account_obligations import lock_obligation_owner
from apps.hardware_requests.lending_privacy import private_refusals
from apps.hardware_requests import notifications
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import (
    InvalidTransition,
    RequestValidationError,
)
from apps.hardware_requests.workflow_utils import lock_active_borrower, locked_request
from apps.inventory import availability
from apps.inventory.availability_stock import product_stock, stock_changes


@dataclass(frozen=True)
class RequesterSnapshot:
    """Identity captured on a request independently from its durable principal.

    The signed-in account's own details, or -- for an account-less request in a space
    without member accounts (#80) -- the name, phone and email the borrower typed, the
    email already proven by a one-time code. Either way `requester_contact_verified`
    keeps its default of True; rows from the retired unverified opt-in keep their False
    flag and the mail suppression it drives.
    """

    username: str
    name: str
    email: str
    phone: str


def submit_request(
    makerspace,
    items,
    requested_for="",
    *,
    requester_principal,
    contact_snapshot,
    audit_actor,
    account_less_marker="",
    contact_key="",
    pickup_from=None,
    pickup_until=None,
    waitlist_entry_id=None,
    submission_key=None,
    after_locks=None,
):
    require_member_account(requester_principal)
    with transaction.atomic():
        from apps.encryption.write_fence import assert_mapped_write_allowed
        from apps.tenant_migration.gate_runtime import assert_write_allowed

        assert_write_allowed(makerspace.id)
        assert_mapped_write_allowed(makerspace.id)
        makerspace = lock_makerspace(makerspace.pk, role="write")
        if submission_key is not None:
            prior = submission_key.replay(makerspace)
            if prior is not None:
                return prior
        from apps.managed_hosting.extra_quotas import check_extra_quota
        check_extra_quota(makerspace, "hardware_requests_monthly")  # decision 328a: refuses only a NEW request
        requester_principal = lock_obligation_owner(requester_principal)
        if after_locks is not None:  # the account-less code is spent here, before its marker is written
            after_locks()
        from apps.hardware_requests.request_submission_locked import submit_locked
        request = submit_locked(
            makerspace, items, requested_for, requester_principal=requester_principal,
            contact_snapshot=contact_snapshot, audit_actor=audit_actor,
            account_less_marker=account_less_marker, contact_key=contact_key,
            pickup_from=pickup_from, pickup_until=pickup_until, waitlist_entry_id=waitlist_entry_id,
        )
        if submission_key is not None:
            submission_key.record(request)
        return request


def accept_request(actor, request, accepted=None):
    with transaction.atomic():
        lock_makerspace(request.makerspace_id, role="write")
        locked = locked_request(request)
        if locked.status != HardwareRequest.Status.PENDING_APPROVAL:
            raise InvalidTransition(
                gettext("Cannot accept hardware request with status {status}.").format(
                    status=gettext(locked.get_status_display()).lower())
            )

        with private_refusals(actor, locked.makerspace_id, locked.requester_id):  # may accept, not manage members
            lock_active_borrower(locked.makerspace, locked.requester)
        items = list(locked.items.select_related("product").order_by("product_id"))
        if accepted is not None:
            unknown = set(accepted) - {item.pk for item in items}
            if unknown:
                raise RequestValidationError(
                    gettext("Accepted quantities reference items that are not in this request.")
                )
        total = 0
        for item in items:
            # accepted is None => accept all (full). A provided map is authoritative:
            # an item not listed is declined (0), so an empty map accepts nothing.
            qty = (
                item.requested_quantity
                if accepted is None
                else int(accepted.get(item.pk, 0))
            )
            if qty < 0 or qty > item.requested_quantity:
                raise RequestValidationError(
                    gettext("Accepted quantity must be between 0 and the requested quantity.")
                )
            item.accepted_quantity = qty
            item.save(update_fields=["accepted_quantity"])
            total += qty

        if total == 0:
            raise RequestValidationError(
                gettext("Accept at least one unit, or reject the request instead.")
            )

        # A claimed waitlist offer's held units become this reservation in the same
        # transaction (release then reserve under the same product lock).
        from apps.hardware_requests import waitlist
        waitlist.convert_claim(locked)
        stock_before = product_stock(
            locked.makerspace_id, [item.product_id for item in items if item.accepted_quantity], lock=True,
        )
        # reserve_for_request now runs the individual-asset guard under its own
        # product row lock, so the check and the reservation can't race apart.
        availability.reserve_for_request(locked)

        from apps.hardware_requests.pickup_windows import deadline_at_accept
        locked.status = HardwareRequest.Status.ACCEPTED
        locked.accepted_by = actor
        locked.accepted_at = timezone.now()
        locked.pickup_until = deadline_at_accept(locked, now=locked.accepted_at)
        locked.save(
            update_fields=["status", "accepted_by", "accepted_at", "pickup_until", "updated_at"]
        )
        audit.record(
            actor,
            "request.accepted",
            makerspace=locked.makerspace,
            target=locked,
            meta={
                "accepted": {item.pk: item.accepted_quantity for item in items},
                "items": [
                    {"item_id": item.pk, "product_id": item.product_id, "accepted": item.accepted_quantity}
                    for item in items
                ],
                "stock": list(stock_changes(locked.makerspace_id, stock_before).values()),
            },
        )
        notifications.notify_request_accepted(locked)
        return locked


def reject_request(actor, request, reason):
    reason = str(reason or "").strip()
    if not reason:
        raise RequestValidationError(gettext("Rejection reason is required."))

    with transaction.atomic():
        locked = locked_request(request)
        if locked.status != HardwareRequest.Status.PENDING_APPROVAL:
            raise InvalidTransition(
                gettext("Cannot reject hardware request with status {status}.").format(
                    status=gettext(locked.get_status_display()).lower())
            )

        from apps.hardware_requests import waitlist
        waitlist.release_claim(locked)
        locked.status = HardwareRequest.Status.REJECTED
        locked.rejection_reason = reason
        locked.save(update_fields=["status", "rejection_reason", "updated_at"])
        audit.record(
            actor,
            "request.rejected",
            makerspace=locked.makerspace,
            target=locked,
            meta={"reason": reason},
        )
        notifications.notify_request_rejected(locked)
        return locked
