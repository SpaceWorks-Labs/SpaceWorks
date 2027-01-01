"""A queued handover is not recorded over one that somebody entered while it waited (offline-423 F1).

"Entered meanwhile" is a record made after the queued one and outside its own offline chain. Such a command fails and
stays with its photo for staff to decide: acknowledge it as already entered, or capture it again as another one.
"""
from datetime import timedelta

from apps.hardware_requests.models import PublicToolLoan, ReplayCommand, ReturnEvent
from apps.hardware_requests.replay_failures import ReplayFailure
from apps.hardware_requests.replay_records import CLOCK_SKEW
from apps.makerspaces.models import StationOperatorLease


def made_at(command):
    """When the queued work was made: the device's time less the allowed clock skew (a fast device clock), but never
    before its shift began (a slow one)."""
    lease = StationOperatorLease.objects.filter(pk=command.operator_lease_id).only("issued_at").first()
    made = command.client_created_at - CLOCK_SKEW
    return max(made, lease.issued_at) if lease else made


def _own_chain(command, field):
    """What earlier commands of the same offline chain recorded."""
    return ReplayCommand.objects.filter(
        makerspace_id=command.makerspace_id, station_id=command.station_id,
        station_session_id=command.station_session_id, aggregate_id=command.aggregate_id,
        **{f"{field}__isnull": False},
    ).values_list(field, flat=True)


def returns_meanwhile(command, request_id, *, everything=False):
    rows = ReturnEvent.objects.filter(makerspace_id=command.makerspace_id, request_id=request_id)
    if not everything:
        rows = rows.filter(created_at__gt=made_at(command))
    return rows.exclude(pk__in=_own_chain(command, "result_return_event_id")).order_by("created_at", "pk")


def refuse_double(command, loan_id=None, *, numbers_checked=False):
    """Called after the domain effect, under its row locks; raising rolls all of it back.

    `numbers_checked`: the return said how many units it showed and `return_stale` agreed, so it includes every
    earlier return and the time rule, which only guesses that for an older client, does not apply (offline-423 N1)."""
    if command.operation_kind == "direct_handout":
        made = PublicToolLoan.objects.get(pk=loan_id)
        if PublicToolLoan.objects.filter(
            makerspace_id=command.makerspace_id, source=PublicToolLoan.Source.ADMIN_DIRECT,
            requester_id=made.requester_id, checked_out_at__gt=made_at(command),
        ).exclude(pk=made.pk).exclude(pk__in=_own_chain(command, "result_loan_id")).exists():
            raise ReplayFailure("handout_recorded_meanwhile")
    elif command.result_return_event is not None and not numbers_checked:
        event = command.result_return_event
        if returns_meanwhile(command, event.request_id).exclude(pk=event.pk).exists():
            raise ReplayFailure("return_recorded_meanwhile")
