"""persona-fx-membership F2 (decision 2121): no discount rule may name membership fees."""
import pytest

from apps.payments.models_pricing_rules import PriceDiscount
from apps.payments.pricing.discount_services import _validate
from apps.payments.pricing.errors import DiscountDomainUnsupported


def test_a_membership_rule_is_refused_with_its_code():
    with pytest.raises(DiscountDomainUnsupported) as refused:
        _validate(PriceDiscount(domains=["loans", "membership"], components=[], percent_bps=1000))
    assert refused.value.status_code == 400
    assert refused.value.detail["code"] == "discount_domain_unsupported"
