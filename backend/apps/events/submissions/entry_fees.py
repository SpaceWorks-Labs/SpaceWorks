"""L21b entry fee per project (X50). The project stays a draft until its fee is paid or waived.

The team leader raises the charge (``request_entry_fee``) and pays it online or at the desk; the
submit transition refuses with ``entry_fee_required`` until then, from the fee's stage on (S17). Disqualification voids a pending fee;
a PAID fee opens a refund DUE case only when the event's "refund on disqualification" switch is set
(#59). Nothing is ever refunded automatically. With ``events.entry_fees`` off nothing is charged.
"""

from django.db import transaction
from django.http import Http404

from .errors import SubmissionError
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES, PAID_PAYMENT_STATUSES


def entry_fee(event):
    from apps.events.judging.feature import ENTRY_FEES, enabled
    from apps.events.judging.options import option
    from apps.payments.availability import charge_tracking_enabled
    if not enabled(event.makerspace, ENTRY_FEES) or not charge_tracking_enabled(event.makerspace, "events"):
        return None  # Nothing is charged, so nothing is held.
    return option(event, "entry_fee")


def fee_stage_position(event):
    """S17: the position of the stage the one entry fee is paid before (default the first), capped at the last."""
    from apps.events.judging.options import option
    from .models_stages import SubmissionStage
    last = SubmissionStage.objects.filter(event=event).order_by("-position").values_list("position", flat=True).first()
    return min(option(event, "entry_fee_stage"), last or 1)


def require_submit_paid(project, event, team, *, stage=None):
    """Called by the submit transition: the entry fee (from its stage on) and a paid team's charge must be settled.

    ``stage`` is the stage being submitted (#178); earlier stages are free, and the fee stays ONE fee per project.
    """
    from apps.events.hackathons.team_payments import team_payment_settled
    from apps.events.programme_charges import find_charge
    if entry_fee(event) and (stage is None or stage.position >= fee_stage_position(event)):
        payment = find_charge(event, "submission_fee", project.pk) if project.pk else None
        if payment is None or payment.status not in PAID_OR_WAIVED_PAYMENT_STATUSES:
            raise SubmissionError("entry_fee_required", 402)
    if not team_payment_settled(team):
        raise SubmissionError("team_payment_required", 402)


def projection(event, project):
    from apps.events.programme_charges import find_charge
    payment = find_charge(event, "submission_fee", project.pk) if project else None
    amount = entry_fee(event)
    return {"required": bool(amount), "amount": amount, "payment_id": payment.pk if payment else None,
            "status": payment.status if payment else ("not_raised" if amount else "not_required"),
            "currency": payment.currency if payment else "",
            "before_stage": fee_stage_position(event) if amount else None}


@transaction.atomic
def request_entry_fee(*, actor, event, team):
    """The leader raises the project's entry fee charge (idempotent). Returns the projection."""
    from apps.events.models import HackathonSubmission
    from apps.events.programme_charges import raise_charge
    if team.leader_id != actor.pk:
        raise SubmissionError("leader_required", 403)
    amount = entry_fee(event)
    if not amount:
        raise Http404
    project = HackathonSubmission.objects.filter(event_id=event.pk, team_id=team.pk).first()
    if project is None:
        raise SubmissionError("project_draft_required", 409)  # Save the draft first; it stays a draft.
    _require_still_in(event, project)
    raise_charge(event=event, subject_type="submission_fee", subject_id=project.pk, member=actor, amount=amount,
                 actor=actor, audit_action="event.submission.fee_raised",
                 target={"type": "project", "id": project.pk, "label": "Project entry fee"})
    return projection(event, project)


def _require_still_in(event, project):
    """B04-F8: a voided fee can be raised again, so a charge that would be raised now (none yet, or a
    voided one) is refused for a project that is out of the event or off a published shortlist."""
    from apps.events.judging.shortlist_seam import not_shortlisted_project_ids
    from apps.events.programme_charges import find_charge
    from apps.payments.models import Payment
    from .models_stages import SubmissionStage
    from .stage_runtime import shortlist_status
    payment = find_charge(event, "submission_fee", project.pk)
    if payment is not None and payment.status != Payment.Status.CANCELED:
        return
    if project.state in ("withdrawn", "disqualified"):
        raise SubmissionError("invalid_transition", 409)
    gates = SubmissionStage.objects.filter(event_id=event.pk, shortlist_after=True)
    if (project.pk in not_shortlisted_project_ids(event)
            or any(shortlist_status(stage, project) == "not_shortlisted" for stage in gates)):
        raise SubmissionError("not_shortlisted", 409)


def on_disqualified(*, event, project, actor):
    """Inside the disqualifying transaction: void a pending fee; a paid one may open a DUE case."""
    from apps.events.judging.options import option
    from apps.events.programme_charges import close_charge
    close_charge(event=event, subject_type="submission_fee", subject_id=project.pk, actor=actor,
                 reason_code="submission_disqualified", audit_action="event.submission.fee_closed",
                 open_due=bool(option(event, "refund_on_disqualification")))
    # Hack-money G16: a prize already paid to this project is owed back. Opening a recovery never
    # charges anyone; staff record repayment (a ledger receipt) or waive it.
    from apps.events.judging.prize_outcomes import open_recoveries_locked
    open_recoveries_locked(event=event, project=project, actor=actor)


def on_reinstated(*, event, project, actor):
    """Inside the reinstating transaction: the entry fee first, because it may refuse; then the prize money.
    True when an open entry-fee refund case was voided."""
    from apps.events.judging.prize_reclaim import on_team_reinstated_locked
    voided = _reinstated_fee(event=event, project=project, actor=actor)
    on_team_reinstated_locked(event=event, project=project, actor=actor)
    return voided


def _reinstated_fee(*, event, project, actor):
    """E-B4 (D7). Reinstating charges nothing, so a project whose fee
    was already refunded (or whose refund staff approved) is refused: it would stand submitted unpaid. An
    OPEN disqualification refund case is voided; a kept or waived fee needs nothing. True when voided."""
    from apps.payments.models import Payment, RefundCase
    from apps.payments.refund_policy import unrefunded_balance
    from apps.payments.services_refund_cases import _lock_payment, void_reversed_due_case
    payment = Payment.objects.filter(makerspace=event.makerspace, subject_type="submission_fee",
                                     subject_id=project.pk).first()
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return False
    locked = _lock_payment(payment.pk)
    if unrefunded_balance(locked) < locked.amount or RefundCase.objects.filter(
            payment=locked, separate_capture=False, status__in=(RefundCase.Status.APPROVED, RefundCase.Status.APPROVAL_FAILED)).exists():
        raise SubmissionError("fee_refunded", 409)
    return void_reversed_due_case(locked, reason_code="submission_disqualified", actor=actor,
                                  reason="project_reinstated") is not None


def on_withdrawn(*, event, project, actor):
    """Hack-money G2, inside the withdrawing transaction: void a pending fee; a paid one opens a DUE
    case only with the event's "refund on withdrawal" switch on."""
    from apps.events.judging.options import option
    from apps.events.judging.prize_outcomes import open_recoveries_locked
    from apps.events.programme_charges import close_charge
    close_charge(event=event, subject_type="submission_fee", subject_id=project.pk, actor=actor,
                 reason_code="submission_withdrawn", audit_action="event.submission.fee_closed",
                 open_due=bool(option(event, "refund_on_withdrawal")))
    open_recoveries_locked(event=event, project=project, actor=actor, reason="withdrawn")


def on_shortlist_published(*, event, actor, stage=None):
    """Hack-money G2: with "refund if not shortlisted" on, a published shortlist (L21b finalists, or a
    submission stage's gate when `stage` is given) opens a DUE case on every PAID entry fee of a
    submitted project that did not advance. Off: paid fees stand.

    Who advanced is asked through `judging.shortlist_seam`.
    """
    from apps.events.judging.options import option
    from apps.events.judging.shortlist_seam import not_shortlisted_project_ids
    from apps.events.programme_charges import close_charge
    if not entry_fee(event) or not option(event, "refund_if_not_shortlisted"):
        return
    for project_id in not_shortlisted_project_ids(event, stage=stage):
        close_charge(event=event, subject_type="submission_fee", subject_id=project_id, actor=actor,
                     reason_code="not_shortlisted", audit_action="event.submission.fee_closed")
