"""Round 11 round-8 shard 01 (decision 832): loan / hardware-request due-date rows from ONE table.

Every check ``(maker, mode, lag)`` is the ``liveness`` contract of ``round11_r5_world_census_D04`` (the stored instant sits at
the scenario day's END in New York; the clock probes ``end - 1us``, ``end``, ``end + 1us``). The operator in each source
decides the mode:

* ``build_overdue_by_borrower`` / ``build_overdue_loans``   ``return_due_at < now``  strictly after the due instant
* ``_borrower_caps``  a plan term applies while ``starts_at <= now`` and ``ends_at > now``
* ``lapse_due_offers`` ``offer_expires_at <= now``  due AT the instant (a sweep: the entry moves to ``lapsed``)
"""
from datetime import timedelta

from tests.census.round11_r8_world_census_D04 import (
    ZERO, effect, liveness, loan, make, new_user, product_of, term_of_new_member,
)
from tests.census.scenarios_census_D04 import key

HR = "apps.hardware_requests.models.HardwareRequest"


def _open(tenant, value):
    return loan(tenant, value)


def _returned(tenant, value):
    return loan(tenant, value, status="returned")


def _overdue_names(invoke, tenant, at, row):
    return {record["borrower"] for record in invoke(tenant.space.pk).records}


def _overdue_requests(invoke, tenant, at, row):
    return {record["request_id"] for record in invoke(tenant.space.pk).records
            if record.get("row_kind") == "holder"}


def _caps(invoke, tenant, at, row):
    return [row.pk] if invoke(tenant.space, row.borrower)[0] == 7 else []


def _caps_end(tenant, value):
    return term_of_new_member(tenant, value, ends=True)


def _caps_start(tenant, value):
    return term_of_new_member(tenant, value, ends=False)


def _offer(tenant, value):
    from apps.hardware_requests.models_loans import LoanWaitlistEntry
    return LoanWaitlistEntry.objects.create(
        makerspace=tenant.space, product=product_of(tenant), user=new_user(), quantity=1, status="offered",
        offered_at=value - timedelta(hours=1), offer_expires_at=value)


def _lapse(invoke, tenant, at, row):
    invoke(now=at)


_TABLE = (
    ("operations.reports_completeness_inventory", "build_overdue_by_borrower",
     ((_open, "due_lt", ZERO), (_returned, "never", ZERO)), _overdue_names,
     {"expect": lambda row: row.requester_name}),
    ("operations.reports_ab_assets", "build_overdue_loans",
     ((_open, "due_lt", ZERO), (_returned, "never", ZERO)), _overdue_requests, {}),
    ("inventory.availability_loan_limits", "_borrower_caps",
     ((_caps_end, "live_gt", ZERO), (_caps_start, "due_lte", ZERO)), _caps, {"scoped": False}),
    ("hardware_requests.waitlist", "lapse_due_offers",
     ((_offer, "due_lte", ZERO),), effect(_lapse, lambda row: row.status == "lapsed"),
     {"scoped": False, "per_probe": True}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)
