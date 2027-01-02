"""Hack-money HTTP adapters (#180). Every write delegates to a workflow that holds the event lock,
the command receipt and the audit; nothing here moves money."""

from rest_framework.response import Response

from . import deposits, team_charges
from .api_common import MONEY, PrivateView, paginated, schema
from .serializers import CommandInput
from .serializers_money import DepositSettlementRead, MissingTeamChargeRead, TeamChargeActionInput, TeamChargeRead


class MissingTeamCharges(PrivateView):
    @schema(summary="List team charges needing attention", response=MissingTeamChargeRead(many=True), page=True,
            description="Confirmed teams missing a charge and closed teams whose charge still needs closing.")
    def get(self, request, pk):
        return paginated(request, team_charges.missing(pk, actor=request.user), MissingTeamChargeRead)


class TeamChargeRaise(PrivateView):
    command_permission = "manage_hackathon"

    @schema(summary="Retry a team charge", request=TeamChargeActionInput, response=TeamChargeRead,
            description="Raise the team's missing charge by default. Send action=close to retry closure "
                        "after commit for a disbanded or rejected team. A closed charge never issues a refund by itself.")
    def post(self, request, pk, team_id):
        return Response(team_charges.raise_now(pk, team_id, actor=request.user, data=request.data))


class DepositSettlement(PrivateView):
    @schema(summary="Preview deposit settlement", response=DepositSettlementRead,
            description="G10: what settling this event's deposits would do, per deposit. events.deposits; "
                        "record_payment or the Event Manager.")
    def get(self, request, pk):
        from .prize_access import event_for_money
        event = event_for_money(request.user, pk)
        return Response(DepositSettlementRead(deposits.summary(event, actor=request.user)).data)


class DepositSettle(PrivateView):
    command_permission = MONEY

    @schema(summary="Settle event deposits", request=CommandInput, response=DepositSettlementRead,
            description="G10: staff approve the settlement batch once, after the event (expected_version = the "
                        "options version). Attendees get refund DUE cases staff still approve; no-shows keep the "
                        "charge. Repeating with the current options version retries unfinished closures. "
                        "409 already_settled / event_not_ended.")
    def post(self, request, pk):
        return Response(deposits.settle(pk, actor=request.user, data=request.data))
