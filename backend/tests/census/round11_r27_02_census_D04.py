"""Round 27 shard 02 (decisions 627, 760, 996): hardware loan eligibility at a membership term boundary (``round11_r5_world_census_D04.liveness``).

* ``renewal_workflow.check_renewal``  a self-service renewal needs an ACTIVE term covering ``timezone.now()``: ``starts_at <= now < ends_at``, so a term ending
  at ``end`` admits the renewal at ``end - 1us`` and refuses it (``membership_lapsed``) at ``end`` and after. Any other refusal would fail the proof.
"""
from datetime import timedelta

from tests.census.round11_r8_world_census_D04 import ZERO, liveness, loan, term_of_new_member
from tests.census.scenarios_census_D04 import key


def renewable_loan(tenant, value):
    term = term_of_new_member(tenant, value)
    return loan(tenant, value + timedelta(days=5), requester=term.borrower, issued_at=value - timedelta(days=2))


def renewal_call(invoke, tenant, at, row):
    from rest_framework.exceptions import ValidationError
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    from apps.makerspaces.platform import module_enabled
    assert module_enabled(row.makerspace, "membership"), "the membership gate is part of the proof"
    policy = MakerspaceLoanPolicy.for_makerspace(row.makerspace)
    policy.loan_renewal_mode = MakerspaceLoanPolicy.RenewalMode.AUTO
    policy.save()
    try:
        invoke(row, policy)
    except ValidationError as refusal:
        assert refusal.detail["code"] == "membership_lapsed", refusal.detail
        return []
    return [row.pk]


_W = "hardware_requests.renewal_workflow"
CASES = {key(_W, "check_renewal"): liveness(key(_W, "check_renewal"), ((renewable_loan, "live_gt", ZERO),), renewal_call)}
DATABASE_CASES = set(CASES)
