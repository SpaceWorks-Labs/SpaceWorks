"""Round 33 lane C, shard 17 (decisions 627, 760, 1016): event payouts - the payee-details reminder and the hold review date.

Built on ``round11_r33c_14_census_D04._bundle`` (the ``finance_bundle`` pytest fixture ported into a plain function, built with the clock frozen at the scenario's day start; the conftest is NOT
changed), in autocommit (``TRANSACTIONAL_CASES``).

* ``reminders.discover``       an open obligation with no payee details is announced once ``created_at <= now - offset`` (INCLUSIVE, an ELAPSED offset): nothing at ``created_at + offset - 1us``, announced at ``created_at + offset``
* ``eligibility_workflow.hold``  a hold needs a review date strictly in the future: ``hold_until > now``; ``hold_until == now`` is refused (``hold_review_date_required``, 400), one microsecond later is placed
"""
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r33c_14_census_D04 import _bundle
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def discover(invoke, case, patch):
    from apps.integrations.notification_money_timing import offsets
    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    b = _bundle(patch, case)
    created = EventPayoutObligation.objects.get(pk=b.obligation.pk).created_at
    steps = list(offsets(b.space, "event_payout.details_reminder"))
    assert steps, (case.name, "the space has a default details reminder ladder")
    for offset in steps:
        for at, announced in ((created + timedelta(seconds=offset) - EDGE, False), (created + timedelta(seconds=offset), True)):
            freeze(patch, at)
            found = [subject for subject in invoke(b.space, at, 100, ZoneInfo("America/New_York")) if subject.kind == f"details:{offset}"]
            assert bool(found) is announced, (case.name, offset, at, found)


def hold(invoke, case, patch):
    from apps.payments.event_payouts.errors import PayoutError
    from apps.payments.event_payouts.eligibility_models import PayoutHold
    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    from tests.payments.event_payouts.conftest import request_for
    b = _bundle(patch, case)
    at = case.bounds[1]
    freeze(patch, at)
    for until, placed in ((at, False), (at + EDGE, True)):
        row = EventPayoutObligation.objects.get(pk=b.obligation.pk)
        data = {"operation_id": uuid4(), "expected_version": row.version, "eligibility_revision": row.eligibility_revision, "kind": "eligibility",
                "reason_code": "finance_review", "hold_until": until, "evidence_refs": []}
        try:
            invoke(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
            code = None
        except PayoutError as refusal:
            code = str(refusal.detail["code"])
        assert (code is None) is placed and (placed or code == "hold_review_date_required"), (case.name, until, code)
        assert PayoutHold.objects.filter(obligation=b.obligation, action="hold").exists() is placed, (case.name, until)


_K = (("reminders", "discover", discover), ("eligibility_workflow", "hold", hold))
CASES = {key("payments.event_payouts." + module, name): callable_case(key("payments.event_payouts." + module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
