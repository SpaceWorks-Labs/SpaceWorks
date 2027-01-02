"""Round 32 lane D shard 17 (decisions 627, 760, 1016): direct handouts (persisted world and routed requests of ``tests/test_admin_direct_loans.py``, New York space), real function bodies.

The world is built AFTER the clock is frozen, so presence, evidence and rows all share the scenario instant.

* ``direct_loan_workflow.issue_direct_loan``  the due instant is the issue instant plus the loan days as CALENDAR days in the space zone, keeping the local wall time: a loan issued at noon three days before the scenario
  day is due at local noon ON the scenario day (23 elapsed hours short across the spring change, 25 over the fall change), never ``issue + 72 h``; the request and its public loan carry the same instant
* ``direct_loan_views.DirectLoanListCreateView.get_queryset``  ``overdue=true`` lists an unreturned loan only STRICTLY after its ``due_at`` (``due_at < now``)
"""
from datetime import UTC, datetime, time, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
LOAN_DAYS = 3


def _world(patch, at):
    from django.conf import settings
    from apps.evidence.storage import EvidenceValidationResult
    from tests import test_admin_direct_loans as direct
    from uuid import uuid4
    patch.setattr(settings, "STORAGE_PRESIGN_METHOD", "post", raising=False)
    patch.setattr(settings, "API_CLIENT_AUTH_REQUIRED", False, raising=False)
    patch.setattr("apps.evidence.storage.finalize_upload", Mock(side_effect=lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png")))
    freeze(patch, at)
    space = direct.make_space("r32d-direct-" + uuid4().hex[:8])
    space.timezone, space.opening_hours, space.default_loan_days = "America/New_York", {}, LOAN_DAYS
    space.save(update_fields=["timezone", "opening_hours", "default_loan_days"])
    admin = direct.make_admin(space)
    product = direct.make_product(space)
    return direct, space, admin, direct.authed(admin), product


def _issue(direct, space, client, product):
    answer = client.post(direct.direct_url(space), direct.direct_payload(items=[{"product_id": product.id, "quantity": 1}]), format="json")
    assert answer.status_code == 201, answer.content
    return answer


def issue(case, patch):
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    issued_at = datetime.combine(case.date - timedelta(days=LOAN_DAYS), time(12, 0), tzinfo=NY)
    direct, space, _admin, client, product = _world(patch, issued_at)
    _issue(direct, space, client, product)
    expected = datetime.combine(case.date, time(12, 0), tzinfo=NY)
    loan, request = PublicToolLoan.objects.get(), HardwareRequest.objects.get()
    assert loan.due_at == expected and request.return_due_at == expected and loan.checked_out_at == issued_at, (case.name, loan.due_at, expected)
    if case.name in ("spring", "fall"):
        assert expected.astimezone(UTC) - issued_at.astimezone(UTC) == timedelta(hours=72 + (-1 if case.name == "spring" else 1)), case.name


def overdue_list(case, patch):
    from apps.hardware_requests.models import PublicToolLoan
    due = case.bounds[1]
    direct, space, _admin, client, product = _world(patch, due - timedelta(days=2))
    _issue(direct, space, client, product)
    loan = PublicToolLoan.objects.get()
    PublicToolLoan.objects.filter(pk=loan.pk).update(due_at=due)
    for at, listed in ((due - EDGE, False), (due, False), (due + EDGE, True)):
        freeze(patch, at)
        answer = client.get(direct.direct_url(space), {"overdue": "true"})
        assert answer.status_code == 200, (case.name, at, answer.content)
        assert (loan.pk in [row["id"] for row in answer.data["results"]]) is listed, (case.name, at)


_H = "hardware_requests."
CASES = {key(_H + "direct_loan_workflow", "issue_direct_loan"): issue, key(_H + "direct_loan_views", "DirectLoanListCreateView.get_queryset"): overdue_list}
TRANSACTIONAL_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/hardware_requests/direct_loan_workflow.py::issue_direct_loan",  # hardware_requests.direct_loan_due.handout_due
)}
MOVED_DATABASE = set()
MOVED_TRANSACTIONAL = set(MOVED_CASES)
TRANSACTIONAL_CASES = TRANSACTIONAL_CASES - MOVED_TRANSACTIONAL
