"""Free staff permits and priced desk sales must retain one pass/charge on retry."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import GuestPass
from apps.makerspaces.local_time import local_now
from apps.payments.models import Payment
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.test_guest_passes import _product, _space
from tests.makerspaces.test_membership_j1 import manager, user

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_payments_ledger]
CASES = {
    "apps.admin_api.views_guest_passes.GuestPassListView:POST": "free",
    "apps.admin_api.views_guest_passes.GuestPassDeskSaleView:POST": "priced",
    "apps.makerspaces.views_guest_passes.DayPassPurchaseView:POST": "member",
}


@pytest.fixture(scope="module")
def pass_world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), seed_context():
        space = _space("census-d02-passes", charges=True)
        actor = manager(space, "census-d02-pass-manager")
        holder = known_here(space, user("census-d02-guest"))  # a stranger is invited (202), not sold a pass (2292b)
        product = _product(space)
        yield space, actor, holder, product


def command(world, kind, transport):
    space, actor, holder, product = world
    body = {"day": local_now(space).date().isoformat()}
    if kind == "member":
        actor = holder
        url = reverse("member-day-pass-purchase", args=[space.pk, product.pk])
    else:
        body["holder_email"] = holder.email
        route = "admin-guest-pass-sale" if kind == "priced" else "admin-guest-passes"
        url = reverse(route, args=[space.pk])
    if kind == "priced":
        body["product_id"] = product.pk
    return prepare_replay(world_for(space, actor, product=product, holder=holder), url,
                          transport=transport, values=body)


@pytest.mark.parametrize("contract", sorted(CASES))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_guest_pass_replay_has_one_permit_one_optional_debt_and_one_issue_audit(pass_world, contract, transport):
    kind = CASES[contract]
    request = command(pass_world, kind, transport)
    body = request.body
    audits = AuditLog.objects.filter(action="membership.guest_pass_issued").count()
    payments = Payment.objects.count()
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    row = GuestPass.objects.get(operation_id=body["operation_id"])
    assert GuestPass.objects.filter(operation_id=body["operation_id"]).count() == 1
    assert AuditLog.objects.filter(action="membership.guest_pass_issued").count() == audits + 1
    assert Payment.objects.count() == payments + int(kind != "free")
    if kind != "free":
        payment = Payment.objects.get(subject_type="guest_pass", subject_id=row.pk)
        assert (payment.amount, payment.currency, payment.provider, payment.status) == (Decimal("12.00"), "usd", "unclaimed", "pending")
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (200 if kind == "free" else 201, first.data)
    unchanged(before)


@pytest.mark.parametrize("contract", sorted(CASES))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_guest_pass_operation_id_cannot_hide_a_changed_pass_day(pass_world, contract, transport):
    request = command(pass_world, CASES[contract], transport)
    changed = request.changed({"day": (local_now(pass_world[0]).date() + timedelta(days=1)).isoformat()})
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    before = request.effects()
    conflict = changed.send()
    with replay_assertion():
        assert (conflict.status_code, conflict.data.get("code")) == (409, "operation_id_reused")
        unchanged(before)
