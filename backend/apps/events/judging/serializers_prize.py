"""Hack-money closed inputs and reads for prize splits, claims, outcomes and prize visibility."""

from django.utils.translation import gettext
from decimal import Decimal

from rest_framework import serializers
from apps.payments.money_fields import MoneyField

from apps.payments.event_payouts.serializers_responses import PayeeTemplate

from .serializers import ClosedSerializer, CommandInput
from .serializers_money import NAME

from apps.payments.money import MONEY  # noqa: E402
from apps.core.input_bounds import MaxItemsValidator
METHODS = ("cash", "upi", "bank_transfer", "card", "cheque", "online", "other")


class ShareRow(ClosedSerializer):
    member_id = serializers.IntegerField(min_value=1)
    amount = MoneyField(**MONEY, min_value=Decimal("0.001"))  # exponent checked per currency


class SplitInput(CommandInput):
    shares = ShareRow(many=True, min_length=1, max_length=50)


class ShareRespondInput(CommandInput):
    pass


class PrizeClaimInput(CommandInput):
    country = serializers.RegexField(r"^[A-Z]{2}$")
    method = serializers.ChoiceField(choices=("bank_transfer", "upi", "paypal", "wise", "cash", "cheque", "other"))
    details = serializers.DictField(child=serializers.CharField(max_length=200, allow_blank=True), validators=[MaxItemsValidator(50)])
    pan = serializers.CharField(max_length=12, allow_blank=True, required=False,
                                help_text="Optional Indian PAN for prize tax (#181). Encrypted; only ever shown masked.")


class RevealInput(CommandInput):
    reason_code = serializers.ChoiceField(choices=("pay_winner", "verify_details", "record_tax"))


class RevealRead(ClosedSerializer):
    share_id = serializers.IntegerField()
    country = serializers.CharField()
    method = serializers.CharField()
    details = serializers.DictField(child=serializers.CharField(allow_blank=True))
    pan = serializers.CharField(allow_blank=True)


class FulfilInput(CommandInput):
    method = serializers.ChoiceField(choices=("handed_over", "shipped", "sponsor_paid", "other"))
    reference = serializers.CharField(max_length=64, allow_blank=True, required=False,
                                      help_text="A tracking number or the sponsor's payment reference.")
    note = serializers.CharField(max_length=300, allow_blank=True, required=False)
    happened_on = serializers.DateField()


class ForfeitInput(CommandInput):
    share_id = serializers.IntegerField(min_value=1, required=False, allow_null=True,
                                        help_text="Forfeit one unpaid share; omit to forfeit the whole prize.")
    note = serializers.CharField(max_length=300)


class RecoveryResolveInput(CommandInput):
    outcome = serializers.ChoiceField(choices=("repaid", "waived"))
    method = serializers.ChoiceField(choices=METHODS, required=False)
    reference = serializers.CharField(max_length=64, allow_blank=True, required=False)
    receipt_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    note = serializers.CharField(max_length=300, allow_blank=True, required=False)
    happened_on = serializers.DateField()

    def validate(self, attrs):
        if attrs["outcome"] == "repaid" and not attrs.get("method"):
            raise serializers.ValidationError({"method": gettext("Say how the money came back.")})
        if attrs["outcome"] == "waived" and not attrs.get("note", "").strip():
            raise serializers.ValidationError({"note": gettext("Say why the money is not being recovered.")})
        return attrs


class ShareRead(ClosedSerializer):
    id = serializers.IntegerField()
    award_id = serializers.IntegerField()
    member_id = serializers.IntegerField(allow_null=True)
    amount = MoneyField(**MONEY)
    state = serializers.CharField()
    version = serializers.IntegerField()
    confirmed_at = serializers.DateTimeField(allow_null=True)


class AwardSplitRead(ClosedSerializer):
    award_id = serializers.IntegerField()
    prize_name = serializers.CharField()
    total = MoneyField(**MONEY, allow_null=True)
    shares = ShareRead(many=True)
    split_open = serializers.BooleanField()


class ClaimRead(ClosedSerializer):
    share_id = serializers.IntegerField(allow_null=True)
    version = serializers.IntegerField()
    state = serializers.ChoiceField(choices=("not_given", "submitted", "verified"))
    country = serializers.CharField(allow_blank=True)
    method = serializers.CharField(allow_blank=True)
    masked_details = serializers.CharField(allow_blank=True)
    pan_masked = serializers.CharField(allow_blank=True)
    verified = serializers.BooleanField()


class OutcomeRead(ClosedSerializer):
    id = serializers.IntegerField()
    event_id = serializers.IntegerField()
    award_id = serializers.IntegerField(allow_null=True)
    share_id = serializers.IntegerField(allow_null=True)
    payout_id = serializers.IntegerField(allow_null=True)
    resolves_id = serializers.IntegerField(allow_null=True)
    prize_name = serializers.CharField(required=False, help_text="On the staff list only.")
    member_name = serializers.CharField(**NAME)
    kind = serializers.CharField()
    method = serializers.CharField(allow_blank=True)
    reference = serializers.CharField(allow_blank=True)
    amount = MoneyField(**MONEY, allow_null=True)
    currency = serializers.CharField(allow_blank=True)
    happened_on = serializers.DateField()
    note = serializers.CharField(allow_blank=True)
    ledger_entry_id = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()
    allowed_actions = serializers.ListField(child=serializers.CharField())


class StaffClaimRow(ClaimRead):
    award_id = serializers.IntegerField()
    prize_name = serializers.CharField()
    member_id = serializers.IntegerField(allow_null=True)
    member_name = serializers.CharField(**NAME)
    amount = MoneyField(**MONEY)
    share_state = serializers.CharField()
    paid_before = serializers.BooleanField(help_text="Paid once, came back: payee details are needed again.")
    claim_deadline = serializers.DateTimeField(allow_null=True, help_text="This person's own claim window.")
    timezone_name = serializers.CharField(help_text="The event's zone; show the deadline in it.")


class KeptPayee(ClosedSerializer):
    country = serializers.CharField(allow_blank=True)
    method = serializers.CharField(allow_blank=True)
    tax_id_on_file = serializers.BooleanField()


class MyPrizeRead(ClosedSerializer):
    award_id = serializers.IntegerField()
    event_id = serializers.IntegerField()
    event_title = serializers.CharField()
    prize_name = serializers.CharField()
    rank = serializers.IntegerField()
    kind = serializers.CharField()
    value_text = serializers.CharField(allow_blank=True)
    status = serializers.CharField()
    currency = serializers.CharField(help_text="The space currency every amount on this prize is in.")
    total = MoneyField(**MONEY, allow_null=True, help_text="Cash prize amount available to the team leader.")
    my_share = ShareRead(allow_null=True)
    my_payout = serializers.DictField(allow_null=True, help_text="gross, tds, net, currency, paid_on of my payout.")
    claim = ClaimRead(allow_null=True)
    claim_deadline = serializers.DateTimeField(allow_null=True)
    paid_before = serializers.BooleanField(help_text="My earlier payment did not stand; I can be paid again.")
    kept_payee = KeptPayee(allow_null=True, help_text="What the space still holds of my earlier claim, to confirm. "
                           "Account details are erased once a prize is paid.")
    timezone_name = serializers.CharField(help_text="The event's zone; show the deadline in it (line-web-02-r3 F4).")
    is_leader = serializers.BooleanField()
    allowed_actions = serializers.ListField(child=serializers.CharField())
    tax_id_requested = serializers.BooleanField(help_text="The space records prize tax (#181): ask for a PAN.")
    payee_templates = PayeeTemplate(many=True, help_text="Where this space can pay a winner (claim action only).")


class PublicPrizeRead(ClosedSerializer):
    name = serializers.CharField()
    track = serializers.CharField(allow_blank=True)
    sponsor = serializers.CharField(allow_blank=True)
    kind = serializers.CharField()
    value_text = serializers.CharField(allow_blank=True)
    amount_per_winner = MoneyField(**MONEY, allow_null=True)
    award_count = serializers.IntegerField()
    currency = serializers.CharField()


class PrizePoolRead(ClosedSerializer):
    currency = serializers.CharField()
    announced_total = MoneyField(**MONEY, help_text="Cash prizes the space pays, times their winners.")
    sponsor_funded = MoneyField(**MONEY, help_text="Paid sponsorship earmarked to this prize pool.")
    paid_gross = MoneyField(**MONEY, help_text="Every payout not reversed, also one paid back later (see recovered).")
    tds_recorded = MoneyField(**MONEY)
    owed = MoneyField(**MONEY, help_text="Announced awards with no standing payout or outcome.")
    recovered = MoneyField(**MONEY, help_text="What winners paid back; not taken off paid_gross.")
    sponsor_direct_awards = serializers.IntegerField()
