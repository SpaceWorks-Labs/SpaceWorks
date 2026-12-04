from datetime import timedelta

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.membership_plan_services import run_membership_renewals
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_renewal_without_charge_keeps_the_plan_price_snapshot(renewal_setup):  # noqa: F811
    space, _, _, plan, term = renewal_setup
    assert plan.renewal_price > 0
    space.enabled_features = sorted(set(space.enabled_features) - {"charges.enabled"})
    space.save(update_fields=["enabled_features"])
    before = Payment.objects.filter(makerspace=space).count()

    result = run_membership_renewals(now=term.ends_at - timedelta(days=1), makerspace_id=space.pk)

    assert (result["opened"], result["charged"], result["failed"]) == (1, 0, 0)
    assert MembershipTerm.objects.get(renewed_from=term).price == plan.renewal_price
    assert Payment.objects.filter(makerspace=space).count() == before
    assert AuditLog.objects.filter(makerspace=space, action="membership.renewed", target_id=str(term.pk)).count() == 1
