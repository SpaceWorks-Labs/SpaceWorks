"""What joining costs: the one calculation behind the join form, the price preview and the first charge."""
from types import SimpleNamespace

from django.utils.translation import gettext

from apps.makerspaces.membership_admission_settings import AdmissionError, settings_for
from apps.makerspaces.membership_plan_payment_mode import is_free
from apps.makerspaces.membership_plan_policy import ZERO, joining_fee_for
from apps.payments.availability import charge_tracking_enabled


def new_joiner_fee(policy, plan):
    """`(fee, currency)` for somebody who was never a member here; a free plan asks for nothing."""
    fee, currency = joining_fee_for(None, policy, plan, None, rejoining=False)
    return (ZERO if is_free(plan) else fee), currency


def admission_quote(makerspace, plan, fee, fee_currency, *, free=False):
    """The frozen price of the first term plus the joining fee."""
    from apps.payments.pricing import quote
    from apps.payments.pricing.rates import Rate

    if plan and fee > 0 and plan.currency != fee_currency:
        raise AdmissionError("membership_currency_mismatch", gettext("The joining fee and plan must use the same currency."))
    free = free or is_free(plan)
    # The effective admission policy already resolved fee/rejoin overrides. Give those
    # rates to the kernel so it rounds each component before summing the debt.
    card = SimpleNamespace(
        currency=plan.currency if plan else fee_currency, mode="paid",
        default=lambda component: Rate(amount=fee if component == "joining_fee" and not free else 0, source="default"))
    return quote(makerspace, "membership", target=None if free or not plan or not plan.amount else plan,
                 params={"joining": True}, discounts=False, card=card)


def new_joiner_quote(makerspace, plan=None):
    """The price of joining on `plan`, else on the default plan; None while the space still uses plain dues."""
    base = settings_for(makerspace)
    plan = plan or base.default_plan
    if plan is None and not base.configured:
        return None
    return admission_quote(makerspace, plan, *new_joiner_fee(base, plan))


def owes_nothing(row, policy):
    """True when joining costs this applicant nothing (free plan, charges untracked, or a zero price)."""
    plan = row.selected_plan
    if is_free(plan) or not charge_tracking_enabled(row.makerspace, "membership"):
        return True
    fee, _currency = joining_fee_for(row.makerspace, policy, plan, row.user, rejoining=row.rejoining)
    return (plan.amount if plan else 0) + fee <= 0
