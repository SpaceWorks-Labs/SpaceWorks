"""R1/R2: HTTP replays preserve ledger prices, currency precision and sponsor intent."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.models import DayPassProduct, GuestPass
from apps.payments.models import Payment
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.test_guest_passes_census_D02 import command
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.test_guest_passes import _product, _space, _sponsor
from tests.makerspaces.test_membership_j1 import manager, user

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_payments_ledger]


@pytest.fixture(autouse=True)
def _no_midtest_usage_flush(monkeypatch):
    """The channel-usage buffer flushes itself once 60 s have passed since the last flush.

    A flush landing between two `request.effects()` snapshots writes a ChannelUsageDay row and
    reads as a replay side effect; pin the flush off so the snapshots compare only the replay.
    """
    monkeypatch.setattr("apps.accounts.channel_usage.LOCAL_FLUSH_SECONDS", 10 ** 9)


def world(amount="12.00", currency="usd"):
    space = _space("guest-pass-r1", charges=True)
    product = _product(space, amount)
    product.currency = currency
    product.save(update_fields=["currency"])
    # Someone this space knows: a stranger's address is invited (202) instead of sold a pass (2292b).
    return space, manager(space, "r1-manager"), known_here(space, user("r1-guest")), product


@pytest.mark.parametrize("kind", ["member", "priced"])
@pytest.mark.parametrize(("amount", "currency", "expected_amount"), [
    ("0.00", "usd", "0"), ("12.00", "usd", "12.00"),
    ("0", "jpy", "0"), ("12", "jpy", "12"),
    ("0.000", "kwd", "0"), ("12.340", "kwd", "12.340"),
])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_sale_replay_uses_frozen_charge_after_catalogue_price_change(
        kind, amount, currency, expected_amount, transport):
    context = world(amount, currency)
    space, _, holder, product = context
    request = command(context, kind, transport)
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    assert (first.data["amount"], first.data["currency"]) == (expected_amount, currency)
    pass_id, payment_id = first.data["pass_id"], first.data["payment_id"]
    assert GuestPass.objects.filter(makerspace=space, holder=holder).count() == 1
    payments = Payment.objects.filter(makerspace=space, subject_type="guest_pass", subject_id=pass_id)
    assert payments.count() == int(bool(Decimal(amount)))
    if Decimal(amount):
        payment = payments.get()
        assert (payment.pk, payment.amount, payment.currency) == (payment_id, Decimal(amount), currency)
    else:
        assert payment_id is None
    assert AuditLog.objects.filter(makerspace=space, action="membership.guest_pass_issued").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="membership.guest_pass_charge_raised").count() == int(
        bool(Decimal(amount)))
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (201, first.data)
    unchanged(before)
    edits = {"amount": Decimal("25.00")}
    if payment_id is not None:
        edits["currency"] = "eur"
    DayPassProduct.objects.filter(pk=product.pk).update(**edits)
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (201, first.data)
    assert GuestPass.objects.filter(makerspace=space, holder=holder).count() == 1
    assert payments.count() == int(bool(Decimal(amount)))
    assert GuestPass.objects.get(makerspace=space, holder=holder).pk == pass_id
    if payment_id is not None:
        payment = payments.get()
        assert (payment.pk, payment.amount, payment.currency) == (payment_id, Decimal(amount), currency)
    unchanged(before)


@pytest.mark.parametrize("replay", [False, True])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_unresolved_sponsor_is_exact_not_found_without_issue_or_replay_effects(replay, transport):
    from apps.accounts.models import User

    request = command(world("0.00"), "free", transport)
    if replay:
        first = request.send()
        assert (first.status_code, first.data.get("code")) == (201, None), first.data
    missing_id = User.objects.order_by("-pk").values_list("pk", flat=True).first() + 1
    changed = request.changed({"sponsor_id": missing_id})
    if not replay:
        # Authenticating the session's first call legitimately records its per-day activity row
        # (channel activity, accounts/channel_activity.py + device_activity.py), for ANY outcome. Absorb
        # that once so the snapshot below isolates what this (rejected) command itself may change.
        warm = changed.send()
        assert (warm.status_code, warm.data.get("code")) == (404, "not_found"), warm.data
    before = request.effects()
    response = changed.send()
    assert (response.status_code, response.data.get("code")) == (404, "not_found"), response.data
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_different_valid_sponsor_still_conflicts_on_replay(transport):
    context = world("0.00")
    sponsor = _sponsor(context[0], "r1-sponsor")
    request = command(context, "free", transport)
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    changed = request.changed({"sponsor_id": sponsor.pk})
    before = request.effects()
    response = changed.send()
    assert (response.status_code, response.data.get("code")) == (409, "operation_id_reused"), response.data
    unchanged(before)
