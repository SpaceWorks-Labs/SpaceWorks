"""Round 27 shard 05 (decisions 627, 760, 996): payments stamped-instant arithmetic (``round11_r24b_world_census_D04.stamps``).

* ``pay_links.create_link``  a pay link expires ``days`` ELAPSED days after the call instant (``expires_at = now + timedelta(days)``), never ``days`` local days: with the clock
  at ``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day, a window across a DST change would land an hour off if it used the tenant calendar. The row is a
  staff-raised, account-less pending charge (the only kind a link may pay).
"""
from datetime import timedelta
from decimal import Decimal

from tests.census.round11_r24b_world_census_D04 import fill, key, mk_world, stamps

DAYS = 7


def staff_charge(case, end):
    from apps.payments.models import Donation, Payment
    world = mk_world(case)
    gift = fill(Donation, world.ctx, makerspace=world.space, amount=Decimal("5"), currency="usd", status="pending", donor=None)
    row = fill(Payment, world.ctx, makerspace=world.space, status="pending", subject_type="donation", subject_id=gift.pk, amount=Decimal("5"),
               currency="usd", member=None, created_by=world.actor)
    row.world = world
    return row


def issue(invoke, row, at):
    invoke(actor=row.world.actor, makerspace_id=row.makerspace_id, payment_id=row.pk, days=DAYS)


def expiry(row):
    from apps.payments.models import PaymentPayLink
    return PaymentPayLink.objects.get(payment=row).expires_at - timedelta(days=DAYS)


_L = "payments.pay_links"
CASES = {key(_L, "create_link"): stamps(key(_L, "create_link"), staff_charge, issue, expiry)}
DATABASE_CASES = set(CASES)
