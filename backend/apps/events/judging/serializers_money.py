"""Hack-money closed inputs and reads (team-charge retry, prize money, deposits)."""

from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from .serializers import ClosedSerializer, CommandInput

from apps.payments.money import MONEY  # noqa: E402

NAME = {"required": False, "allow_blank": True,
        "help_text": "On staff lists only; empty when the viewer may not be shown this person."}


class MissingTeamChargeRead(ClosedSerializer):
    team_id = serializers.IntegerField()
    team_name = serializers.CharField()
    leader_id = serializers.IntegerField()
    leader_name = serializers.CharField(**NAME)
    amount = MoneyField(**MONEY, allow_null=True)
    currency = serializers.CharField()
    required_action = serializers.ChoiceField(choices=("raise", "close"))


class TeamChargeActionInput(CommandInput):
    action = serializers.ChoiceField(choices=("raise", "close"), required=False)


class DepositRow(ClosedSerializer):
    payment_id = serializers.IntegerField()
    registration_id = serializers.IntegerField()
    member_id = serializers.IntegerField(allow_null=True)
    member_name = serializers.CharField(**NAME)
    amount = MoneyField(**MONEY)
    currency = serializers.CharField()
    payment_status = serializers.CharField()
    outcome = serializers.ChoiceField(choices=("return", "void", "keep", "none"),
                                      help_text="return: a refund DUE case staff approve; void: pending, not owed; "
                                                "keep: a no-show keeps the charge; none: already decided.")


class DepositSettlementRead(ClosedSerializer):
    event_id = serializers.IntegerField()
    amount = MoneyField(**MONEY, allow_null=True)
    requires_submission = serializers.BooleanField()
    settled_at = serializers.DateTimeField(allow_null=True)
    event_ended = serializers.BooleanField()
    rows = DepositRow(many=True)
    retry_count = serializers.IntegerField()


class TeamChargeRead(ClosedSerializer):
    team_id = serializers.IntegerField()
    payment_id = serializers.IntegerField(allow_null=True)
    status = serializers.CharField()
    amount = MoneyField(**MONEY, allow_null=True)
    currency = serializers.CharField(allow_blank=True)
