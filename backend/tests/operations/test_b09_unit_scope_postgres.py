"""backend-B09 F3 and F5: dashboard money and refund badges show what the screens they open list (PostgreSQL)."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.operations.dashboard_attention import money
from apps.operations.dashboard_counts import build_dashboard
from apps.payments import refund_case_access
from apps.payments.models import Payment, RefundCase
from tests.admin_api.test_member_scope_b15 import World

pytestmark = pytest.mark.django_db(transaction=True)


def _charge(world, membership, amount):
    return Payment.objects.create(
        makerspace=world.space, member=membership.user, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
        subject_id=membership.pk, amount=Decimal(amount), currency="inr", status=Payment.Status.PENDING,
        created_by=world.boss,
    )


def test_pending_tile_and_refund_badge_cover_only_the_leads_unit():
    world = World("b09-money")
    _charge(world, world.near, "100.00")
    far = _charge(world, world.far, "900.00")
    RefundCase.objects.create(payment=far, kind="due", area="membership", reason_code="membership_cancelled")

    narrowed = build_dashboard(world.space, actor=world.lead)
    assert narrowed["pending_payments"] == 1
    assert narrowed["outstanding_by_currency"] == {"inr": "100.00"}
    assert build_dashboard(world.space, actor=world.boss)["pending_payments"] == 2

    for actor, expected in ((world.lead, 0), (world.boss, 1)):
        badge = next(row for row in money(actor, world.space, timezone.now()) if "refund_cases_open" in str(row))
        assert refund_case_access.visible_cases(actor, world.space.pk).count() == expected
        assert badge["count"] == expected
