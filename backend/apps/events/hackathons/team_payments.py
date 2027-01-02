"""L21b paid teams (C-39): the LEADER PAYS ONCE, one fixed price per team (Q-E1).

- The charge is raised after the team is confirmed (C-34): when a team-together cohort is confirmed,
  or, in the other team modes, when the team's roster locks. It is raised on the leader at that
  moment, once; adding or removing members never re-prices it and never refunds.
- The team is HELD while the leader pays: its project cannot be submitted until the charge is paid
  or waived (`team_payment_settled`).
- A rejected, declined, expired or withdrawn cohort, or a disbanded team, closes the charge: a pending
  one is voided, a paid one opens a refund DUE case for the leader's payment (#59). Never a refund.
There is no per-member mode. With `events.paid_teams` off nothing is charged and nothing is held.
"""

from django.db import transaction

from apps.audit.constants import EVENT_TEAM_PAYMENT_DUE_ACTION
from apps.payments.constants import PAID_PAYMENT_STATUSES

CLOSED_COHORT = ("rejected", "declined", "expired", "withdrawn")


def team_fee(event):
    from apps.events.judging.feature import PAID_TEAMS, enabled
    from apps.events.judging.options import option
    from apps.payments.availability import charge_tracking_enabled
    if not enabled(event.makerspace, PAID_TEAMS) or not charge_tracking_enabled(event.makerspace, "events"):
        return None
    return option(event, "team_fee")


def raise_team_charge(team, actor=None):
    from apps.events.programme_charges import raise_charge
    return raise_charge(event=team.event, subject_type="team_registration", subject_id=team.pk, member=team.leader,
                        amount=team_fee(team.event), actor=actor, audit_action="event.team.payment_raised",
                        target={"type": "team", "id": team.pk, "label": "Team registration"})


def team_payment_settled(team):
    from apps.events.programme_charges import find_charge
    if not team_fee(team.event):
        return True
    payment = find_charge(team.event, "team_registration", team.pk)
    return _team_balance_is_settled(payment)


def _team_balance_is_settled(payment):
    from apps.payments.models import Payment, RefundCase
    from apps.payments.refund_case_money import about
    from apps.payments.refund_policy import unrefunded_balance

    if payment is None:
        return False
    if payment.status == Payment.Status.WAIVED:
        return True
    return payment.status in PAID_PAYMENT_STATUSES and unrefunded_balance(payment) == payment.amount and not RefundCase.objects.filter(
        about("team_rejected"), payment=payment,
        status__in=(RefundCase.Status.OPEN, RefundCase.Status.APPROVED, RefundCase.Status.APPROVAL_FAILED),
    ).exists()


def close_team_charge(team, actor=None, *, only_when_closed=False):
    from apps.events.programme_charges import close_charge
    # Hack-money G1: a cohort withdrawn because the space cancelled the event is owed for that reason.
    reason = "event_cancelled" if team.event.status == "cancelled" else "team_rejected"
    # Re-check after the payment lock. A concurrent team restoration also takes that lock.
    may_close = (lambda: _closed_teams(team.event).filter(pk=team.pk).exists()) if only_when_closed else None
    return close_charge(event=team.event, subject_type="team_registration", subject_id=team.pk, actor=actor,
                        reason_code=reason, audit_action="event.team.payment_closed", may_close=may_close)


def missing_charges(event):
    """Hack-money G15: teams that owe a team charge that was never raised (a failed signal).

    A team is owed a charge once confirmed: a locked roster outside team-together mode, or a
    confirmed team-together cohort. Disbanded teams and closed cohorts owe nothing.
    """
    from apps.events.programme_charges import find_charge
    from .admission_models import HackathonApplicationCohort
    from .team_models import HackathonTeam
    if event.status == "cancelled" or not team_fee(event):
        return []
    together = _team_mode_for_event(event.pk) == "team_together"
    confirmed = set(HackathonApplicationCohort.objects.filter(event_id=event.pk, state="confirmed")
                    .values_list("team_id", flat=True))
    teams = HackathonTeam.objects.filter(event_id=event.pk).select_related("leader", "event__makerspace").order_by("pk")
    teams = teams.filter(pk__in=confirmed).exclude(state="disbanded") if together else teams.filter(state="locked")
    return [team for team in teams if (payment := find_charge(event, "team_registration", team.pk)) is None
            or (payment.status != "pending" and not _team_balance_is_settled(payment))]


def _closed_teams(event):
    from django.db.models import Q
    from .admission_models import HackathonApplicationCohort
    from .team_models import HackathonTeam

    teams = HackathonTeam.objects.filter(event=event)
    if event.status == "cancelled":
        return teams
    cohorts = HackathonApplicationCohort.objects.filter(event=event, state__in=CLOSED_COHORT).values("team_id")
    return teams.filter(Q(state="disbanded") | Q(pk__in=cohorts))


def charges_to_close(event):
    from apps.events.programme_charges import _has_due_case, find_charge
    from apps.payments.models import Payment
    from apps.payments.refund_policy import refundable_balance

    for team in _closed_teams(event).order_by("pk"):
        payment = find_charge(event, "team_registration", team.pk)
        if payment is None:
            continue
        if payment.status == Payment.Status.PENDING or (
            payment.status in PAID_PAYMENT_STATUSES
            and refundable_balance(payment) > 0 and not _has_due_case(payment)
        ):
            yield team, payment


def retry_close(event, team_id, actor):
    from django.http import Http404
    from apps.events.programme_charges import find_charge

    if not _closed_teams(event).filter(pk=team_id).exists():
        raise Http404
    payment = find_charge(event, "team_registration", team_id)
    if payment is None:
        raise Http404
    transaction.on_commit(lambda: _apply(team_id, close=True, actor=actor), robust=True)
    return payment


def raise_missing(event, team_id, actor):
    """Staff "raise charge now" (G15): idempotent through `raise_charge`; 404 for a team owing nothing."""
    from django.http import Http404
    from apps.events.programme_charges import find_charge
    from .team_models import HackathonTeam
    if not HackathonTeam.objects.filter(pk=team_id, event_id=event.pk).exists():
        raise Http404
    team = next((row for row in missing_charges(event) if row.pk == team_id), None)
    if team is None:
        existing = find_charge(event, "team_registration", team_id)
        if existing is None:
            raise Http404  # This team owes no charge (not confirmed, disbanded, or no team fee).
        return existing
    return raise_team_charge(team, actor)


def _team_mode_for_event(event_id):
    from .admission_models import HackathonConfig
    return HackathonConfig.objects.filter(event_id=event_id).values_list("team_mode", flat=True).first()


def subject_starts_at(payment):
    """Refund policy reference time for both L21b subjects: the event's start."""
    from apps.events.models import HackathonSubmission, HackathonTeam
    model = HackathonSubmission if payment.subject_type == "submission_fee" else HackathonTeam
    return model.objects.filter(
        pk=payment.subject_id, event__makerspace_id=payment.makerspace_id,
    ).values_list("event__starts_at", flat=True).first()


def _team_mode(team):
    from .admission_models import HackathonConfig
    return HackathonConfig.objects.filter(event_id=team.event_id).values_list("team_mode", flat=True).first()


def _team_saved(sender, instance, **kwargs):
    if kwargs.get("raw"):
        return
    team_id, state = instance.pk, instance.state
    if state == "locked" and _team_mode(instance) == "team_together":
        return  # A team-together cohort is charged when it is CONFIRMED, not when it seals.
    if state not in ("locked", "disbanded"):
        return
    if state == "locked":
        _mark_due(instance)
    transaction.on_commit(lambda: _apply(team_id, close=state == "disbanded"))


def _cohort_saved(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.team_id:
        return
    if instance.state == "confirmed":
        _mark_due(instance.team)
        transaction.on_commit(lambda: _apply(instance.team_id, close=False))
    elif instance.state in CLOSED_COHORT:
        transaction.on_commit(lambda: _apply(instance.team_id, close=True))


def _mark_due(team):
    """Stored with the change, so the refund sweep can raise a charge the hook below failed to raise."""
    from apps.audit.services import record
    if team_fee(team.event):
        record(None, EVENT_TEAM_PAYMENT_DUE_ACTION, makerspace=team.event.makerspace, target=team, meta={"event_id": team.event_id})


def _apply(team_id, *, close, actor=None):
    import logging
    from .team_models import HackathonTeam
    team = HackathonTeam.objects.select_related("event__makerspace", "leader").filter(pk=team_id).first()
    if team is None:
        return
    try:
        if close:
            if _closed_teams(team.event).filter(pk=team_id).exists():
                close_team_charge(team, actor, only_when_closed=True)
        else:
            if not _closed_teams(team.event).filter(pk=team_id).exists():
                raise_team_charge(team, actor)
    except Exception:  # never fail the team or admission change itself; staff can raise it by hand
        logging.getLogger(__name__).exception("Team charge update failed", extra={"team_id": team_id})
        if close:
            from apps.audit.services import record
            record(actor, "event.team.payment_close_failed", makerspace=team.event.makerspace, target=team,
                   meta={"event_id": team.event_id})


def connect_signals():
    from django.db.models.signals import post_save
    from .admission_models import HackathonApplicationCohort
    from .team_models import HackathonTeam
    post_save.connect(_team_saved, sender=HackathonTeam, dispatch_uid="events.team_payments.team_saved")
    post_save.connect(_cohort_saved, sender=HackathonApplicationCohort, dispatch_uid="events.team_payments.cohort_saved")
