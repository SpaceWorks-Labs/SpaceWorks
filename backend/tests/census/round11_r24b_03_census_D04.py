"""Round 24B shard 03 (decisions 627, 760, 996): payment decision stamps and the price-drop finders' "not started yet" boundary.

* ``gateway_poll._abandon`` (native rail), ``checkout_expiry.forget_closed_checkout``  ``stripe_checkout_session_expired_at`` is the call instant
* ``settlement_supersede.supersede_open_settlements``  ``decided_at`` of the superseded proposal;  ``offline_claims.finish_claim``  ``decided_at`` of the claim
* ``pay_links.mark_used``  ``last_used_at`` of the first use
* ``price_drop.find_tickets``  an event is skipped once ``starts_at <= now`` (strict: a seat still counts at ``starts_at - 1us``)
* ``price_drop.find_bookings``  only a booking with ``starts_at > now`` is re-quoted
* ``price_drop.find_membership``  an UPCOMING term is ``starts_at > now``; a RUNNING term is ``starts_at <= now < ends_at``
"""
from datetime import timedelta
from decimal import Decimal

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, fill, freeze, key, mk_world, reread, stamp, stamps


def payment(world, **extra):
    """A pending donation charge of ``world`` (a real donation per charge: one charge per subject)."""
    from apps.payments.models import Donation, Payment
    gift = fill(Donation, world.ctx, makerspace=world.space, amount=Decimal("5"), currency="usd", status="pending", donor=world.member)
    values = {"status": "pending", "subject_type": "donation", "subject_id": gift.pk, "amount": Decimal("5"), "currency": "usd",
              "member": world.member, **extra}
    return fill(Payment, world.ctx, makerspace=world.space, **values)


def native(case, end):
    from apps.payments.models import Payment
    return payment(mk_world(case), online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT)


def superseded(case, end):
    from apps.payments.models import SettlementConfirmation
    world = mk_world(case)
    return fill(SettlementConfirmation, world.ctx, payment=payment(world), amount=Decimal("5"),
                status=SettlementConfirmation.Status.AWAITING)


def claim(case, end):
    from apps.payments.models import PaymentClaim
    world = mk_world(case)
    row = fill(PaymentClaim, world.ctx, payment=payment(world), amount=Decimal("5"), status=PaymentClaim.Status.SUBMITTED)
    row.actor = world.actor
    return row


def link(case, end):
    from apps.payments.models import PaymentPayLink
    world = mk_world(case)
    return fill(PaymentPayLink, world.ctx, payment=payment(world), expires_at=end + timedelta(days=30))


def _forget(invoke, row, at):
    invoke(row)


def forgotten(row):
    return row.stripe_checkout_session_expired_at


def tickets(invoke, case, patch):
    from apps.payments.price_drop import find_tickets as module
    from apps.events.models import Event, EventRegistration
    end, probes = edges(case)
    for at, counted in zip(probes, (True, False, False), strict=True):
        world = mk_world(case)
        event = fill(Event, world.ctx, makerspace=world.space, title="Census", starts_at=end, ends_at=end + timedelta(hours=1),
                     is_public=True, status="published")
        registration = fill(EventRegistration, world.ctx, event=event, member=world.member, status=EventRegistration.Status.REGISTERED)
        seen = []
        # every seat the finder still looks at asks for its charges; a started event's seats are not asked about
        patch.setattr(module, "seat_charges", lambda row: (seen.append(row.pk), ([], False))[1])
        freeze(patch, at)
        invoke(event)
        assert (registration.pk in seen) is counted, (case.name, at)


def bookings(invoke, case, patch):
    from apps.bookings.models import BookableSpace, Booking
    from apps.payments.price_drop import find_bookings
    end, probes = edges(case)
    for at, counted in zip(probes, (True, False, False), strict=True):
        world = mk_world(case)
        room = BookableSpace.objects.create(makerspace=world.space, name="Census room", created_by=world.actor)
        booking = Booking.objects.create(space=room, member=world.member, name="Census", email="census@example.test", phone="1",
                                         starts_at=end, ends_at=end + timedelta(hours=1), status=Booking.Status.CONFIRMED)
        asked = []
        patch.setattr(find_bookings, "settled_payments", lambda space, kind, ids: (asked.extend(ids), {})[1])
        freeze(patch, at)
        invoke(world.space)
        assert (booking.pk in asked) is counted, (case.name, at)


def membership(invoke, case, patch):
    from apps.makerspaces.models import MembershipTerm
    from apps.payments.price_drop import find_membership
    end, probes = edges(case)
    day = timedelta(days=1)
    for at, upcoming in zip(probes, (True, False, False), strict=True):
        world = mk_world(case)
        stamp(world.term, starts_at=end, ends_at=end + 30 * day, price=Decimal("10"), status=MembershipTerm.Status.ACTIVE)
        seen, paid = [], []
        patch.setattr(find_membership, "_charge_for", lambda term: (seen.append(term.pk), (None, None))[1])
        patch.setattr(find_membership, "_paid", lambda space, subject_type, subject_id: (paid.append(subject_id), None)[1])
        freeze(patch, at)
        invoke(world.plan)
        assert (world.term.pk in seen) is upcoming, (case.name, at, "upcoming starts_at > now")
    for at, running in zip(probes, (True, False, False), strict=True):
        world = mk_world(case)
        stamp(world.term, starts_at=end - 30 * day, ends_at=end, status=MembershipTerm.Status.ACTIVE)
        paid = []
        patch.setattr(find_membership, "_paid", lambda space, subject_type, subject_id: (paid.append(subject_id), None)[1])
        freeze(patch, at)
        invoke(world.plan)
        assert (world.term.pk in paid) is running, (case.name, at, "running ends_at > now")


_GP, _CE, _SS, _OC, _PL = ("payments.gateway_poll", "payments.checkout_expiry", "payments.settlement_supersede", "payments.offline_claims",
                           "payments.pay_links")
_PD = "payments.price_drop."
_PAY = "apps.payments.models.Payment"
CASES = {
    key(_GP, "_abandon"): stamps(key(_GP, "_abandon"), native, lambda invoke, row, at: invoke(row.pk), reread(_PAY, "stripe_checkout_session_expired_at")),
    key(_CE, "forget_closed_checkout"): stamps(key(_CE, "forget_closed_checkout"), lambda case, end: payment(mk_world(case)), _forget, forgotten),
    key(_SS, "supersede_open_settlements"): stamps(key(_SS, "supersede_open_settlements"), superseded,
                                                   lambda invoke, row, at: invoke(row.payment), reread("apps.payments.models.SettlementConfirmation", "decided_at")),
    key(_OC, "finish_claim"): stamps(key(_OC, "finish_claim"), claim, lambda invoke, row, at: invoke(row, row.actor, confirmed=True),
                                     reread("apps.payments.models.PaymentClaim", "decided_at")),
    key(_PL, "mark_used"): stamps(key(_PL, "mark_used"), link, lambda invoke, row, at: invoke(row), reread("apps.payments.models.PaymentPayLink", "last_used_at")),
    key(_PD + "find_tickets", "find_tickets"): callable_case(key(_PD + "find_tickets", "find_tickets"), tickets),
    key(_PD + "find_bookings", "find_bookings"): callable_case(key(_PD + "find_bookings", "find_bookings"), bookings),
    key(_PD + "find_membership", "find_membership"): callable_case(key(_PD + "find_membership", "find_membership"), membership),
}
DATABASE_CASES = set(CASES)
