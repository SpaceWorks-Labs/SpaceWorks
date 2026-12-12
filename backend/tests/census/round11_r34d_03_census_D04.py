"""Round 34 lane D shard 03 (decisions 627, 760, 1016): loans and kiosk replay (persisted worlds of the hardware_requests suites, New York space), real function bodies.

* ``self_checkout_issue.checkout_tool``  the due instant is the issue instant plus the loan days as CALENDAR days in the space zone (``handout_world`` + a product QR): issued at local noon three days before the scenario day it is due
  at local noon ON the scenario day (23 / 25 elapsed hours short / over across a DST change), on the request and on the public loan alike
* ``loan_charges_rental.raise_rental``  rental days are LOCAL wall-clock days rounded up (``days_between``, decision 1042, the convention ``build_loans.late_lines`` shares): exactly 3 local days are 3 days, one microsecond more is 4, one less is 3 (71 / 73 elapsed hours across a DST change still bill 3);
  at checkout from issue to due, at return from issue to ``now``
* ``replay_prepare._upload_again``  a retried authorization is refused (``evidence_invalid``) once the byte reservation has ``expires_at <= now`` (inclusive; fine one microsecond earlier), and renews it to ``max(old, now + URL TTL)``
* ``return_helpers.flip_individual_asset_returns``  every returned asset link is stamped ``returned_at`` with the return instant, on the exact-asset path and on the returned-quantity path
"""
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
LOAN_DAYS = 3


def checkout(case, patch):
    from apps.boxes.models import QrCode
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    from apps.hardware_requests.self_checkout_issue import checkout_tool
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
    issued_at = datetime.combine(case.date - timedelta(days=LOAN_DAYS), time(12, 0), tzinfo=NY)
    freeze(patch, issued_at)
    space, _client, actor, product, issue, _returned = handout_world(False, patch)
    space.timezone, space.opening_hours = "America/New_York", {}
    space.save(update_fields=["timezone", "opening_hours"])
    product.loan_days = LOAN_DAYS
    product.save(update_fields=["loan_days"])
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    loan = checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)
    expected = datetime.combine(case.date, time(12, 0), tzinfo=NY)
    assert PublicToolLoan.objects.get(pk=loan.pk).due_at == expected, (case.name, loan.due_at, expected)
    assert HardwareRequest.objects.get(pk=loan.request_id).return_due_at == expected, case.name
    if case.name in ("spring", "fall"):
        assert expected.astimezone(UTC) - issued_at.astimezone(UTC) == timedelta(hours=72 + (-1 if case.name == "spring" else 1)), case.name


def _local_days(start, days):
    from apps.makerspaces.local_time import add_local_days
    from types import SimpleNamespace
    return add_local_days(SimpleNamespace(timezone="America/New_York"), start, days)


def _rental_request(space, name, issued_at, due_at):
    from apps.hardware_requests.models import HardwareRequest
    from tests.return_helpers import make_accepted_request, make_product
    request = make_accepted_request(space, make_product(space, name=name), 1)
    HardwareRequest.objects.filter(pk=request.pk).update(issued_at=issued_at, return_due_at=due_at, status=HardwareRequest.Status.ISSUED)
    request.refresh_from_db()
    return request


def rental(case, patch):
    from decimal import Decimal
    from apps.hardware_requests.loan_charges_rental import raise_rental
    from apps.payments.models import PricingDefault
    from tests.payments.pricing.helpers import pricing_space, rate
    patch.setattr("apps.payments.services_checkout.create_checkout_url", lambda *args, **kwargs: "")
    freeze(patch, case.now)
    start = case.bounds[0]
    day = timedelta(hours=24)
    # per loan 1.00 + 2.00 per day (cap 9.00): 3 days -> 7.00, 4 days -> 9.00
    amounts = {3: Decimal("7.00"), 4: Decimal("9.00")}
    space, staff = pricing_space("r34d-rent-" + case.name)
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    rate(space, "loans", rental_per_loan="1.00", rental_per_day=("2.00", {"cap": Decimal("9.00")}))
    # Decision 1042: three LOCAL days (the same wall time), compared as absolute UTC instants.
    start = start.astimezone(UTC)
    end = _local_days(start, 3).astimezone(UTC)
    ends = ((end - EDGE, 3), (end, 3), (end + EDGE, 4))
    for index, (due, days) in enumerate(ends):
        request = _rental_request(space, f"checkout-{index}", start, due)
        payment = raise_rental(request, staff, at="checkout")
        assert payment is not None and payment.amount == amounts[days], (case.name, due, payment and payment.amount)
    # At return the deferral is recorded at issue, then the close prices issue -> now.
    PricingDefault.objects.filter(makerspace=space, domain="loans").update(rental_timing="at_return")
    for index, (now, days) in enumerate(ends):
        request = _rental_request(space, f"return-{index}", start, start + day)
        assert raise_rental(request, staff, at="checkout") is None
        payment = raise_rental(request, staff, at="return", now=now)
        assert payment is not None and payment.amount == amounts[days], (case.name, "return", now, payment and payment.amount)


@contextmanager
def replay_world(patch):
    from tests.census.round11_r34d_world_census_D04 import SettingsShim, raw_fixture
    from tests.hardware_requests import replay_helpers
    raw = raw_fixture(replay_helpers.replay_env)
    wrapper = SettingsShim()
    try:
        yield raw(wrapper, patch)
    finally:
        wrapper.finalize()


def upload_again(case, patch):
    from django.conf import settings
    from django.db import transaction
    from apps.hardware_requests.models import ReplayCommand
    from apps.hardware_requests.replay_failures import ReplayFailure
    from apps.hardware_requests.replay_prepare import _upload_again
    from apps.makerspaces.models import StorageQuotaReservation
    from tests.hardware_requests.replay_helpers import envelope, prepare
    at = case.now
    freeze(patch, at)
    with replay_world(patch) as env:
        data = envelope(env, "reviewed_issue", {"request_id": env.request.pk}, evidence={"evidence_type": "issue", "content_type": "image/jpeg", "size": 4})
        assert prepare(env, data).status_code == 200
        command = ReplayCommand.objects.get(makerspace=env.space)
        assert command.state == ReplayCommand.State.PREPARED and command.evidence_id is not None

        def again():
            with transaction.atomic():
                return _upload_again(ReplayCommand.objects.get(pk=command.pk), None)

        again()
        row = StorageQuotaReservation.objects.get(makerspace=env.space)
        ttl = timedelta(seconds=settings.EVIDENCE_URL_TTL_SECONDS)
        for expires_at, refused in ((at + EDGE, False), (at, True), (at - EDGE, True)):
            StorageQuotaReservation.objects.filter(pk=row.pk).update(expires_at=expires_at)
            if refused:
                try:
                    again()
                except ReplayFailure as failure:
                    assert failure.code == "evidence_invalid", (case.name, expires_at)
                    continue
                raise AssertionError((case.name, expires_at, "expected evidence_invalid"))
            assert again()["evidence_id"] == command.evidence_id
            # Renewed to a whole URL TTL after signing (the old expiry was one microsecond ahead).
            assert StorageQuotaReservation.objects.get(pk=row.pk).expires_at == at + ttl, case.name


def flip(case, patch):
    from apps.hardware_requests.models import HardwareRequestItemAsset
    from tests.return_helpers import authenticated_client, return_payload, return_url
    from tests.test_individual_asset_returns import _issue_assets, make_return_evidence
    from tests.test_serialized_handout import setup_individual_issue
    patch.setattr("apps.evidence.storage.object_exists", Mock(return_value=True))
    freeze(patch, case.now)
    space, admin, _product, request, issue_evidence = setup_individual_issue("r34d-flip-" + case.name, quantity=2)
    assets = _issue_assets(patch, admin, request, issue_evidence, quantity=2)
    client = authenticated_client(admin)
    item = request.items.get()
    # Exact-asset path: return one named asset at +1 minute.
    first_at = case.now + timedelta(minutes=1)
    freeze(patch, first_at)
    payload = return_payload(request, make_return_evidence(space, admin), remark="One back.")
    payload["resolutions"] = [{"item_id": item.id, "returned": 1, "damaged": 0, "missing": 0, "assets": [{"asset_id": assets[0].id, "outcome": "returned"}]}]
    assert client.post(return_url(request), payload, format="json").status_code == 200
    # Returned-quantity path: the remaining asset at +2 minutes.
    second_at = case.now + timedelta(minutes=2)
    freeze(patch, second_at)
    payload = return_payload(request, make_return_evidence(space, admin), remark="Rest back.")
    answer = client.post(return_url(request), payload, format="json")
    assert answer.status_code == 200, answer.content
    stamps = {link.asset_id: link.returned_at for link in HardwareRequestItemAsset.objects.filter(request_item=item)}
    assert stamps == {assets[0].id: first_at, assets[1].id: second_at}, (case.name, stamps)


_H = "hardware_requests."
CASES = {
    key(_H + "self_checkout_issue", "checkout_tool"): checkout,
    key(_H + "loan_charges_rental", "raise_rental"): rental,
    key(_H + "replay_prepare", "_upload_again"): upload_again,
    key(_H + "return_helpers", "flip_individual_asset_returns"): flip,
}
DATABASE_CASES = set(CASES)
