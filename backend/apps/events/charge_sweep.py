"""The second attempt at programme charge steps that run after a commit: a failed or killed hook loses them.

`refund_sweep.programme_steps` covers cancelled events. This covers the rest: the deposit of a cancelled or
rejected place, a deposit return staff approved, the charge of a team that left, and a team charge that was
never raised. Every step asks again under the locks whether it is still due, so whoever was faster (a person
accepted again, a team that left) leaves it nothing to do. Work from before the space came here by a move or a
restore is left to staff.
"""
from django.db import transaction
from django.db.models import Q

from apps.audit.constants import EVENT_TEAM_PAYMENT_DUE_ACTION
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import Payment

from .models import Event, EventRegistration

#: Written in the transaction that makes a team owe its fee. Only such a team is charged by the sweep: a fee or
#: a switch turned on later never charges teams by itself (staff still can, "raise charge now").
TEAM_DUE = EVENT_TEAM_PAYMENT_DUE_ACTION


def missed_steps(space, *, since):
    """`(subject, work)` for every unfinished step, as `refund_sweep` yields them."""
    from apps.tenant_migration.space_history import here_since

    here = here_since(space)
    since = since if here is None else max(since, here)
    yield from _cancelled_places(space, since=since)
    yield from _approved_returns(space, since=since)
    yield from _left_teams(space, since=since, here=here)
    yield from _unraised_teams(space, since=since)


def _open(payment):
    """Pending, or paid and still not put before staff."""
    from .refund_sweep import _owes

    return payment.status == Payment.Status.PENDING or (
        payment.status in PAID_PAYMENT_STATUSES and _owes(payment))


def _close(event, subject_type, payment_id, subject_id, reason, still_due):
    from .programme_charges import CLOSE_ACTIONS, close_charge

    return lambda: close_charge(event=event, subject_type=subject_type, subject_id=subject_id, actor=None,
                                payment_id=payment_id, reason_code=reason, may_close=still_due,
                                audit_action=CLOSE_ACTIONS[subject_type])


def _deposits(space):
    return Payment.objects.filter(makerspace=space, subject_type="event_deposit",
                                  status__in=(Payment.Status.PENDING, *PAID_PAYMENT_STATUSES))


def _cancelled_places(space, *, since):
    from .judging.deposits import _decisions
    from .refund_sweep import rejected_at

    rejected = rejected_at(space, since)
    places = dict(EventRegistration.objects.filter(event__makerspace=space).exclude(
        event__status=Event.Status.CANCELLED).filter(
        Q(status=EventRegistration.Status.CANCELLED, cancelled_at__gte=since)
        | Q(status=EventRegistration.Status.REJECTED, pk__in=list(rejected))).values_list("pk", "event_id"))
    events = Event.objects.select_related("makerspace").in_bulk(set(places.values()))
    for payment in _deposits(space).filter(subject_id__in=places).order_by("pk"):
        if _open(payment) and not _decisions().filter(payment=payment).exists():
            yield ("event_deposit", payment.subject_id), _close(
                events[places[payment.subject_id]], "event_deposit", payment.pk, payment.subject_id,
                "registration_cancelled", lambda pk=payment.subject_id: _place_ended(pk))


def _place_ended(registration_id):
    return EventRegistration.objects.filter(pk=registration_id, status__in=(
        EventRegistration.Status.CANCELLED, EventRegistration.Status.REJECTED)).exists()


def _approved_returns(space, *, since):
    from .judging.deposits import _retry_charges, plan
    from .judging.models_options import HackathonProgrammeOptions

    for row in HackathonProgrammeOptions.objects.filter(
            event__makerspace=space, deposits_settled_at__gte=since).exclude(
            event__status=Event.Status.CANCELLED).select_related("event__makerspace").order_by("pk"):
        closing = dict(_retry_charges(row.event, plan(row.event)))
        for payment in _deposits(space).filter(pk__in=closing).order_by("pk"):
            if _open(payment):
                yield ("event_deposit", payment.subject_id), _close(
                    row.event, "event_deposit", payment.pk, payment.subject_id, "deposit_returned",
                    lambda event=row.event, pk=payment.pk: pk in dict(_retry_charges(event, plan(event))))


def _team_events(space, *, since, **charged):
    return Event.objects.filter(makerspace=space, ends_at__gte=since, **charged).exclude(
        status=Event.Status.CANCELLED).select_related("makerspace").order_by("pk")


def _left_teams(space, *, since, here):
    """A team keeps no time of leaving, so in a moved or restored space only charges raised since then count."""
    from .hackathons.team_payments import charges_to_close, close_team_charge

    charged = Payment.objects.filter(makerspace=space, subject_type="team_registration",
                                     status__in=(Payment.Status.PENDING, *PAID_PAYMENT_STATUSES))
    if here is not None:
        charged = charged.filter(created_at__gte=here)
    raised = set(charged.values_list("pk", flat=True))
    for event in _team_events(space, since=since, hackathon_teams__in=_teams_of(charged)).distinct():
        for team, payment in charges_to_close(event):
            if payment.pk in raised and _open(payment):
                yield ("team_registration", team.pk), lambda team=team: close_team_charge(
                    team, only_when_closed=True)


def _teams_of(payments):
    from .hackathons.team_models import HackathonTeam

    return HackathonTeam.objects.filter(pk__in=payments.values("subject_id"))


def _unraised_teams(space, *, since):
    from .hackathons.team_payments import missing_charges
    from .programme_charges import find_charge

    due = {int(pk) for pk in AuditLog.objects.filter(
        makerspace=space, action=TEAM_DUE, created_at__gte=since).values_list("target_id", flat=True)}
    if not due:
        return
    for event in _team_events(space, since=since, hackathon_teams__pk__in=due).distinct():
        for team in missing_charges(event):
            if team.pk in due and find_charge(event, "team_registration", team.pk) is None:
                yield ("team_registration", team.pk), lambda event=event, pk=team.pk: _raise_owed(event, pk)


@transaction.atomic
def _raise_owed(event, team_id):
    """The first charge of a team that owes it now. Every team change holds the space more strongly than this."""
    from .hackathons.team_payments import missing_charges, raise_team_charge
    from .programme_charges import find_charge

    lock_makerspace(event.makerspace_id, role="write", no_key=True)
    event = Event.objects.select_related("makerspace").get(pk=event.pk)
    team = next((row for row in missing_charges(event) if row.pk == team_id), None)
    if team is None or find_charge(event, "team_registration", team_id) is not None:
        return None
    return raise_team_charge(team)
