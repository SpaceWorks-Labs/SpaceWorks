"""Round 32 lane D shard 10 (decisions 627, 760, 1016): loan close charges (persisted world of ``tests/hardware_requests/test_loan_payments.py``), real function bodies.

* ``loan_charges_return.raise_late_fee``  lateness is the ELAPSED time past ``return_due_at`` rounded up to whole days: a return AT the due instant owes nothing, one microsecond later is one late day, exactly 24 h is still
  one day, 24 h + 1 us is two (2.00 per day), never a calendar-day count across the DST change
* ``loan_charges_return.on_request_closed``  the post-commit seam prices the RECORDED return time (``closed_at``), never the (later) clock of the delayed callback; an explicit ``now`` wins over it
"""
from datetime import timedelta
from decimal import Decimal

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
RATE = Decimal("2.00")


def _world(patch, slug):
    from apps.hardware_requests import loan_charges_common
    from apps.evidence.storage import EvidenceValidationResult
    from tests.hardware_requests.test_loan_payments import loan_space
    patch.setattr(loan_charges_common, "create_checkout", lambda payment: None)
    patch.setattr("apps.payments.services_checkout.create_checkout_url", lambda *args, **kwargs: "")
    patch.setattr("apps.evidence.storage.finalize_upload", lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png"))
    return loan_space(slug, loan_late_fee_per_day=RATE)


def _request(space, staff, due, **columns):
    from tests.return_helpers import make_issued_request, make_product
    request = make_issued_request(space, staff, [(make_product(space), 1)])
    type(request).objects.filter(pk=request.pk).update(return_due_at=due, **columns)
    request.refresh_from_db()
    return request


def _fee(request):
    from apps.payments.models import Payment
    return Payment.objects.filter(makerspace=request.makerspace, subject_type=Payment.SubjectType.LOAN_LATE_FEE, subject_id=request.pk).first()


def late_fee(case, patch):
    from apps.hardware_requests.loan_charges_return import raise_late_fee
    space, staff = _world(patch, "r32d-late")
    due = case.bounds[1]
    for lateness, owed in ((timedelta(), None), (EDGE, RATE), (DAY, RATE), (DAY + EDGE, 2 * RATE)):
        request = _request(space, staff, due)
        got = raise_late_fee(request, staff, due + lateness)
        assert (got.amount if got is not None else None) == owed, (case.name, lateness)
        assert (_fee(request).amount if owed else _fee(request)) == owed, (case.name, lateness)


def closed(case, patch):
    from apps.hardware_requests.loan_charges_return import on_request_closed
    from apps.hardware_requests.models import HardwareRequest
    space, staff = _world(patch, "r32d-close")
    recorded = case.bounds[1]
    for lateness, owed in ((DAY, RATE), (DAY + EDGE, 2 * RATE)):
        request = _request(space, staff, recorded - lateness, status=HardwareRequest.Status.RETURNED, closed_at=recorded)
        freeze(patch, recorded + 30 * DAY)
        got = on_request_closed(request.pk, staff)
        assert got is not None and got.amount == owed and _fee(request).amount == owed, (case.name, lateness, "priced at closed_at, not at the callback clock")
    request = _request(space, staff, recorded - DAY, status=HardwareRequest.Status.RETURNED, closed_at=recorded - 5 * DAY)
    got = on_request_closed(request.pk, staff, now=recorded + EDGE)
    assert got is not None and got.amount == 2 * RATE, (case.name, "an explicit now beats the recorded time")


_L = "hardware_requests.loan_charges_return"
CASES = {key(_L, "raise_late_fee"): late_fee, key(_L, "on_request_closed"): closed}
DATABASE_CASES = set(CASES)
