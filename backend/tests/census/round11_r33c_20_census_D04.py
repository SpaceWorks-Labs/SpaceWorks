"""Round 33 lane C, shard 20 (decisions 627, 760, 1016): event payouts - the payee and eligibility stamps, on ``round11_r33c_14_census_D04._bundle``.

The bundle is the ``finance_bundle`` pytest fixture as a plain function (clock frozen at the scenario day start; the conftest is NOT changed); every step below is the real service of
``test_ledger.ready_payee`` / ``test_payee_and_export`` run with the clock frozen at the probe instant. Autocommit (``TRANSACTIONAL_CASES``), as the module's own suite runs.

* ``eligibility_workflow.publish_locked``  the acknowledgement is stamped with the instant it was made (``PayoutEligibility.acknowledged_at == now``), through the real ``acknowledge`` command
* ``payee_workflow.review``                a verified payee carries the verification instant (``verified_at == now``)
* ``payee_workflow.put``                   a replaced, never-used payee revision is terminal at the call instant and purged ``payee_purge_days`` ELAPSED days later
  (``terminal_financial_at == now``, ``purge_due_at == now + days``)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r33c_14_census_D04 import _bundle
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _ready(patch, case, at):
    from tests.payments.event_payouts.test_ledger import ready_payee
    b = _bundle(patch, case)
    freeze(patch, at)
    return b, ready_payee(b)


def publish(invoke, case, patch):
    from apps.payments.event_payouts.eligibility_models import PayoutEligibility
    at = case.bounds[1]  # one world per case: the bundle's claim identity is a fixed contract value
    b, _payee = _ready(patch, case, at)
    stamped = list(PayoutEligibility.objects.filter(obligation=b.obligation, acknowledged_at__isnull=False).values_list("acknowledged_at", flat=True))
    assert stamped == [at], (case.name, at, stamped)


def review(invoke, case, patch):
    at = case.bounds[1]
    _b, payee = _ready(patch, case, at)
    payee.refresh_from_db()
    assert payee.verified_at == at, (case.name, at, payee.verified_at)


def put(invoke, case, patch):
    from django.conf import settings
    from apps.payments.event_payouts.payee_models import EventPayeeRevision
    from apps.payments.event_payouts.retention_policy import payee_purge_days
    from tests.payments.event_payouts.conftest import request_for
    end = case.bounds[1]
    if not hasattr(settings, "EVENT_PAYOUT_TENANT_POLICIES"):
        settings.EVENT_PAYOUT_TENANT_POLICIES = {}  # defined first so monkeypatch has an original to restore at teardown
    b, payee = _ready(patch, case, end)
    patch.setattr(settings, "EVENT_PAYOUT_TENANT_POLICIES", {str(b.space.pk): {"templates": [["IN", "cash", "cash", 1]]}}, raising=False)
    b.obligation.refresh_from_db()
    data = {"operation_id": uuid4(), "expected_version": b.obligation.version, "expected_payee_version": payee.version, "country": "IN", "method": "cash",
            "template_key": "cash", "template_version": 1, "details": {"holder_name": "Corrected owner"}, "disclosure_version": 1}
    freeze(patch, end)
    invoke(request=request_for(b.owner, data), obligation_id=b.obligation.pk, data=data)
    old = EventPayeeRevision.objects.get(pk=payee.pk)
    assert old.state == "superseded" and old.terminal_financial_at == end, (case.name, old.state, old.terminal_financial_at)
    assert old.purge_due_at == end + timedelta(days=payee_purge_days()), (case.name, old.purge_due_at)


_K = (("eligibility_workflow", "publish_locked", publish), ("payee_workflow", "review", review), ("payee_workflow", "put", put))
CASES = {key("payments.event_payouts." + module, name): callable_case(key("payments.event_payouts." + module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
