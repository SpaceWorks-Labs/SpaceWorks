"""Round 32A shard 08 (decisions 627, 760, 1016): the platform payment cohort.

* ``reports_platform_services._payment_rows``  a Connect charge is counted in the window when ``created_at`` is in ``[start, end)``, on the finance seam's dated rows; a stranger tenant's
  payment never leaks into the attributed ids
"""
from tests.census.round11_op_world_census_D04 import pending_charge
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, window_case
from tests.census.scenarios_census_D04 import key


def connect_charge(tenant, at, i):
    from apps.payments.models import Payment
    payment = pending_charge(tenant.world)
    Payment.objects.filter(pk=payment.pk).update(provider="stripe", stripe_provider="connect", created_at=at)
    return payment


def payment_rows(invoke, tenant, window):
    return list(invoke({tenant.space.pk}, window))


_PAYMENTS = key("operations.reports_platform_services", "_payment_rows")
CASES = {_PAYMENTS: window_case(_PAYMENTS, payment_rows, ((connect_charge, HALF_OPEN),))}
DATABASE_CASES = set(CASES)
