"""Round 12 shard 05 (decisions 832, 898): the loan due-date family - one issued-loan world, the due instant stored at the scenario day's END.

Same probe clocks (``end - 1us``, ``end``, ``end + 1us``; a fresh tenant per check). A loan's due date is an absolute instant, never a calendar day:

* ``member_loans.member_loans``  the member's loan list flags ``overdue`` only when ``return_due_at < now`` (strict: due AT the instant is not overdue yet)
* ``loan_context_report_common.loan_metrics``  ``overdue_count`` is 1 only for an outstanding loan with ``due < now`` (strict)
* ``services_return_reminders._run_legacy_return_reminders``  an issued loan with no loan policy gets its single reminder once ``return_due_at <= now`` (inclusive),
  and the claim stamps ``return_reminder_sent_at``
"""
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO, effect, loan
from tests.census.scenarios_census_D04 import key

_M, _L, _R = "makerspaces.member_loans", "operations.loan_context_report_common", "hardware_requests.services_return_reminders"


def _due(tenant, value):
    return loan(tenant, value, field="return_due_at")


def _member_loans(invoke, tenant, at, row):
    return [entry["request_id"] for entry in invoke(tenant.space, tenant.member, at) if entry["overdue"]]


def _metrics(invoke, tenant, at, row):
    return [row.pk] if invoke(row, at)["overdue_count"] else []


def _reminders(invoke, tenant, at, row):
    invoke(now=at, limit=200)


def _reminded(row):
    return row.return_reminder_sent_at is not None


CASES = {
    key(_M, "member_loans"): liveness(key(_M, "member_loans"), ((_due, "due_lt", ZERO),), _member_loans),
    key(_L, "loan_metrics"): liveness(key(_L, "loan_metrics"), ((_due, "due_lt", ZERO),), _metrics, scoped=False),
    key(_R, "_run_legacy_return_reminders"): liveness(key(_R, "_run_legacy_return_reminders"), ((_due, "due_lte", ZERO),),
                                                      effect(_reminders, _reminded), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
