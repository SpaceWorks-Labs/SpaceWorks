"""Round 34 lane D shard 01 (decisions 627, 1027): reviewed-request issue, real function body (persisted ``test_handover_mutation_pins_0120.issuable`` world, New York space).

* ``handover_workflow.issue_request``  the default due time is the issue instant plus the loan days as CALENDAR days in the space zone, keeping the local wall time: a request issued at noon three days
  before the scenario day is due at local noon ON the scenario day (23 elapsed hours short across the spring change, 25 over the fall change), never ``issue + 72 h``. The world is built AFTER the clock is frozen.
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

NY = ZoneInfo("America/New_York")
LOAN_DAYS = 3


def issue(case, patch):
    from apps.evidence.storage import EvidenceValidationResult
    from apps.hardware_requests import workflow
    from tests.hardware_requests.test_handover_mutation_pins_0120 import issuable
    result = EvidenceValidationResult(size=123, content_type="image/png")
    patch.setattr("apps.evidence.storage.finalize_upload", lambda evidence, limit: result)
    issued_at = datetime.combine(case.date - timedelta(days=LOAN_DAYS), time(12, 0), tzinfo=NY)
    freeze(patch, issued_at)
    space, staff, _product, _box, request, evidence = issuable("r34d-issue-" + case.name, quantity=1, loan_days=LOAN_DAYS)
    space.timezone, space.opening_hours = "America/New_York", {}
    space.save(update_fields=["timezone", "opening_hours"])
    issued = workflow.issue_request(staff, request, evidence.pk, "handed over")
    expected = datetime.combine(case.date, time(12, 0), tzinfo=NY)
    assert issued.issued_at == issued_at and issued.return_due_at == expected, (case.name, issued.return_due_at, expected)
    if case.name in ("spring", "fall"):
        assert expected.astimezone(UTC) - issued_at.astimezone(UTC) == timedelta(hours=72 + (-1 if case.name == "spring" else 1)), case.name


CASES = {key("hardware_requests.handover_workflow", "issue_request"): issue}
DATABASE_CASES = set(CASES)
