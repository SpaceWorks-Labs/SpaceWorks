"""Hack-money G10: an optional refundable commitment deposit per hackathon (`events.deposits`, off).

- Raised once on the member when their place is CONFIRMED (`service_payments.create_for_registered_
  registration`, the same seam as a registration charge, so approval events charge on approval and
  never before it, C-34). A crew place never owes one. Subject `event_deposit`, events money.
- A cancelled or rejected place closes it like any programme charge: a pending deposit is voided, a
  paid one gets a refund DUE case for staff to decide (#59). An event cancellation closes them all.
- After the event, staff approve ONE settlement batch. A person who checked in (and submitted, when
  the event requires it) gets a DUE case for the full deposit (`deposit_returned`) and a pending one is
  voided; a no-show keeps the charge (audited `deposit_forfeited`). Money never moves on its own:
  each returned deposit is still a refund case a staff member approves.
"""

from django.utils.translation import gettext
import logging

from django.db import transaction
from django.http import Http404
from django.utils import timezone

from apps.audit.services import record
from .boundary import command, mutation
from .prize_access import recorder_owner
from .errors import ProgrammeError
from .serializers import CommandInput, validated
from apps.payments.constants import PAID_PAYMENT_STATUSES

logger = logging.getLogger(__name__)
DEPOSITS = "events.deposits"
SUBJECT = "event_deposit"


def deposit_amount(event):
    from apps.payments.availability import charge_tracking_enabled
    from .feature import enabled
    from .options import option
    if not enabled(event.makerspace, DEPOSITS) or not charge_tracking_enabled(event.makerspace, "events"):
        return None
    return option(event, "deposit_amount")


def raise_deposit(registration, actor):
    """Inside the confirming transaction: record the deposit once (None when off or not owed)."""
    if registration.member_id is None or registration.is_crew:
        return None
    amount = deposit_amount(registration.event)
    if not amount:
        return None
    from apps.events.programme_charges import raise_charge
    return raise_charge(event=registration.event, subject_type=SUBJECT, subject_id=registration.pk,
                        member=registration.member, amount=amount, actor=actor, audit_action="event.deposit.raised",
                        target={"type": "registration", "id": registration.pk, "label": "Refundable deposit"})


def close_deposits_after_commit(event, actor, registration_ids):
    """Places cancelled or rejected one by one close their deposits after commit (provider I/O never
    runs under the event lock). An event cancellation passes None: `close_for_cancelled_event` owns it."""
    from apps.payments.models import Payment
    if not registration_ids:
        return
    rows = list(Payment.objects.filter(makerspace=event.makerspace, subject_type=SUBJECT,
                                       subject_id__in=registration_ids, status__in=("pending", *PAID_PAYMENT_STATUSES))
                .values_list("pk", "subject_id"))
    if rows:
        transaction.on_commit(lambda: _close(event.pk, actor, rows, "registration_cancelled"))


def _close(event_id, actor, charges, reason_code):
    from apps.events.models import Event
    from apps.events.programme_charges import close_charge
    event = Event.objects.select_related("makerspace").get(pk=event_id)
    for payment_id, subject_id in charges:
        try:
            close_charge(event=event, subject_type=SUBJECT, subject_id=subject_id, actor=actor,
                         reason_code=reason_code, audit_action="event.deposit.closed", payment_id=payment_id)
        except Exception:
            logger.exception("Deposit close failed", extra={"subject_id": subject_id})
            record(actor, "event.deposit.close_failed", makerspace=event.makerspace, target=event,
                   meta={"event_id": event_id, "registration_id": subject_id, "payment_id": payment_id,
                         "reason_code": reason_code})


def _came(event, require_submission):
    """Registration ids that count as attended: checked in, and in a submitted project if required."""
    from apps.events.models import EventRegistration, HackathonSubmission
    attended = dict(EventRegistration.objects.filter(event=event, status="attended").values_list("pk", "member_id"))
    if not require_submission:
        return set(attended)
    submitted = set()
    for members in (HackathonSubmission.objects.filter(event_id=event.pk, current_snapshot__isnull=False)
                    .exclude(state="withdrawn").values_list("current_snapshot__sealed_member_ids", flat=True)):
        submitted.update(members or ())
    return {pk for pk, member_id in attended.items() if member_id in submitted}


def _decisions():
    """The cases that say what happens to a deposit. A member's own request that was withdrawn or declined
    decided nothing, unless our own decision had joined it or was stored as one (`_has_due_case`); nor did a
    cancellation that was taken back when the person was readmitted. A case for a duplicate payment is about
    other money."""
    from django.db.models import Q
    from apps.events.programme_charges import CLOSING_REASONS
    from apps.payments.models import RefundCase
    from apps.payments.refund_case_money import about
    ours = Q()
    for reason in CLOSING_REASONS:
        ours |= about(reason)
    return RefundCase.objects.filter(separate_capture=False).exclude(
        ~Q(pk__in=RefundCase.objects.filter(ours).values("pk")),
        kind=RefundCase.Kind.REQUEST, status__in=(RefundCase.Status.WITHDRAWN, RefundCase.Status.DECLINED),
    ).exclude(pk__in=RefundCase.objects.filter(
        about("registration_cancelled"), status=RefundCase.Status.VOID).values("pk"))


def plan(event):
    """What the batch would do, one row per deposit: return | void | keep | none (already decided)."""
    from apps.payments.models import Payment
    from apps.payments.refund_policy import refundable_balance
    from django.db.models import OuterRef, Subquery
    from .options import option
    came = _came(event, bool(option(event, "deposit_requires_submission")))
    from apps.events.models import EventRegistration
    members = dict(EventRegistration.objects.filter(event=event).values_list("pk", "member_id"))
    rows = []
    payments = Payment.objects.filter(makerspace=event.makerspace, subject_type=SUBJECT, subject_id__in=members)
    current = payments.filter(subject_id=OuterRef("subject_id")).order_by("-programme_generation", "-pk")
    for payment in payments.filter(pk=Subquery(current.values("pk")[:1])).order_by("pk"):
        if payment.status not in ("pending", *PAID_PAYMENT_STATUSES) or _decisions().filter(payment=payment).exists():
            outcome = "none"
        elif payment.status in PAID_PAYMENT_STATUSES and refundable_balance(payment) <= 0:
            outcome = "none"  # staff already gave it all back
        elif payment.subject_id in came:
            outcome = "return" if payment.status in PAID_PAYMENT_STATUSES else "void"
        else:
            outcome = "keep"
        rows.append({"payment_id": payment.pk, "registration_id": payment.subject_id,
                     "member_id": members.get(payment.subject_id), "amount": payment.amount,
                     "currency": payment.currency, "payment_status": payment.status, "outcome": outcome})
    return rows


def require_settler(actor, event):
    from .feature import require_capability
    from .payouts import may_record
    from apps.events.services_preflight import fresh_actor
    live = fresh_actor(actor)
    if not may_record(live, event.makerspace_id):
        from apps.admin_api.permissions import deny_local  # 593(1): 403 with standing, after the switch (673)
        deny_local(live, event.makerspace_id, before=lambda _id: require_capability(event, DEPOSITS))
    require_capability(event, DEPOSITS)


def summary(event, *, actor):
    from .options import option
    require_settler(actor, event)
    settled_at = option(event, "deposits_settled_at")
    from .people_names import with_people
    rows = with_people(plan(event), actor=actor, event=event, fields={"member_id": "member_name"})
    return {"event_id": event.pk, "amount": option(event, "deposit_amount"),
            "requires_submission": bool(option(event, "deposit_requires_submission")),
            "settled_at": settled_at, "event_ended": event.ends_at <= timezone.now(),
            "rows": rows, "retry_count": len(_retry_charges(event, rows)) if settled_at else 0}


def _retry_charges(event, rows):
    from apps.audit.models import AuditLog

    audits = AuditLog.objects.filter(makerspace=event.makerspace, target_type="events.event",
                                     target_id=str(event.pk))
    log = audits.filter(action="event.deposit.settled").first()
    approved = log.meta.get("closing_payment_ids") if log else None
    if approved is None:
        # Existing batches recorded forfeitures individually.
        forfeited = set(audits.filter(action="event.deposit.forfeited").values_list("meta__payment_id", flat=True))
        approved = {item["payment_id"] for item in rows if item["outcome"] in ("return", "void")} - forfeited
    decided = set(_decisions().filter(payment_id__in=approved).values_list("payment_id", flat=True))
    return [(item["payment_id"], item["registration_id"]) for item in rows if item["payment_id"] in approved
            and item["payment_id"] not in decided and item["payment_status"] in ("pending", *PAID_PAYMENT_STATUSES)]


def settle(event_id, *, actor, data):
    """Staff approve the batch once, after the event, and can retry unfinished closures."""
    from .models_options import HackathonProgrammeOptions
    values = validated(CommandInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: recorder_owner(event, actor, deposit=True),
                  capability_command="judging.deposits.settle", capability_context={'data': data}) as (event, _):
        require_settler(actor, event)

        def run():
            row = HackathonProgrammeOptions.objects.select_for_update().filter(event=event).first()
            if row is None or not row.deposit_amount:
                raise Http404
            if row.version != values["expected_version"]:
                raise ProgrammeError("stale_version", gettext("This item changed."), current_version=row.version)
            if event.ends_at > timezone.now():
                raise ProgrammeError("event_not_ended", gettext("Settle deposits after the event ends."))
            rows = plan(event)
            to_close = {item["payment_id"]: item["registration_id"] for item in rows if item["outcome"] in ("return", "void")}
            if row.deposits_settled_at is not None:
                closing = _retry_charges(event, rows)
                if not closing:
                    raise ProgrammeError("already_settled", gettext("Deposits for this event were already settled."))
                record(actor, "event.deposit.settlement_retried", makerspace=event.makerspace, target=event,
                       meta={"event_id": event.pk, "payment_ids": [payment_id for payment_id, _ in closing]})
                transaction.on_commit(lambda: _close(event.pk, actor, closing, "deposit_returned"))
                return {"event_id": event.pk, "amount": row.deposit_amount, "requires_submission":
                        row.deposit_requires_submission, "settled_at": row.deposits_settled_at, "event_ended": True,
                        "rows": rows, "retry_count": len(closing)}
            for item in rows:
                if item["outcome"] == "keep":
                    record(actor, "event.deposit.forfeited", makerspace=event.makerspace, target=event,
                           meta={"event_id": event.pk, "payment_id": item["payment_id"],
                                 "reason_code": "deposit_forfeited"})
            row.deposits_settled_at = timezone.now()
            row.version += 1
            row.save(update_fields=["deposits_settled_at", "version", "updated_at"])
            counts = {kind: sum(1 for item in rows if item["outcome"] == kind) for kind in ("return", "void", "keep")}
            record(actor, "event.deposit.settled", makerspace=event.makerspace, target=event,
                   meta={"event_id": event.pk, "return": counts["return"], "void": counts["void"],
                         "keep": counts["keep"], "closing_payment_ids": list(to_close)})
            closing = list(to_close.items())
            if closing:
                transaction.on_commit(lambda: _close(event.pk, actor, closing, "deposit_returned"))
            return {"event_id": event.pk, "amount": row.deposit_amount, "requires_submission":
                    row.deposit_requires_submission, "settled_at": row.deposits_settled_at, "event_ended": True,
                    "rows": rows, "retry_count": len(closing)}
        return command(event, actor, values, path="deposits/settle", run=run)
