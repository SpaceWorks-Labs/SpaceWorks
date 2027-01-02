"""Round 11 lane qz (decision 759): the shop sweep's instant boundaries.

A shop order's ``expires_at`` and ``paid_at`` are absolute instants. The lapse sweep selects an order whose
window ends AT or before ``now`` (inclusive), and a reminder is owed once ``now`` reaches ``paid_at`` plus the
configured number of ELAPSED 24-hour days (a reminder never waits for a local midnight). Each witness stores
the instant at the scenario's New York day end, runs the real function with the clock at ``end - 1us``, ``end``
and ``end + 1us`` and compares with literals; another tenant's order and a switched-off shop never change the
answer.
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def order(space, **values):
    from apps.shop.models import ShopOrder

    return ShopOrder.objects.create(makerspace=space, currency="INR", pickup_code=uuid4().hex[:8].upper(), **values)


def spaces(case):
    from tests.shop.helpers import shop_space

    token = uuid4().hex[:10]
    return shop_space("qz-shop-" + token), shop_space("qz-other-" + token), shop_space("qz-off-" + token)


def switch_shop_off(space):
    from apps.makerspaces.models import Makerspace

    Makerspace.objects.filter(pk=space.pk).update(enabled_modules=[], enabled_features=[])


def due_lapses(case, invoke, patch):
    from apps.shop.models import ShopOrder

    space, other, off = spaces(case)
    switch_shop_off(off)
    end = case.bounds[1]
    online, held = ShopOrder.Channel.ONLINE, ShopOrder.Status.HELD
    lapsing = order(space, channel=online, status=held, expires_at=end).pk
    order(space, channel=online, status=held, expires_at=end + DAY)  # a later window never lapses early
    order(space, channel=online, status=ShopOrder.Status.PAID, expires_at=end)  # a paid order never lapses
    order(space, channel=ShopOrder.Channel.POS, status=held, expires_at=end)  # counter orders have no online hold
    order(space, channel=online, status=held)  # no window set
    order(off, channel=online, status=held, expires_at=end)  # shop switched off: nothing runs
    foreign = order(other, channel=online, status=held, expires_at=end).pk
    for at, expected in ((end - EDGE, []), (end, [lapsing, foreign]), (end + EDGE, [lapsing, foreign])):
        freeze(patch, at)
        assert sorted(invoke(50)) == sorted(expected), (at, case.name)
    assert len(invoke(1)) == 1  # the pass is bounded by its limit


def due_reminders(case, invoke, patch):
    """A paid order is a candidate from its due instant for three days, oldest payment first."""
    from apps.shop.models import ShopOrder

    space, other, off = spaces(case)
    switch_shop_off(off)
    end = case.bounds[1]
    paid = ShopOrder.Status.PAID
    newer = order(space, status=paid, paid_at=end - 3 * DAY).pk
    older = order(space, status=paid, paid_at=end - 7 * DAY).pk
    order(space, status=paid, paid_at=end - 11 * DAY)  # both steps fell due too long ago
    order(space, status=paid, paid_at=end - 7 * DAY, reminders_sent=2)  # both reminders already sent
    order(space, status=ShopOrder.Status.HELD, paid_at=end - 3 * DAY)  # not paid
    order(space, status=paid)  # no payment instant
    order(off, status=paid, paid_at=end - 3 * DAY)
    foreign = order(other, status=paid, paid_at=end - 3 * DAY).pk
    freeze(patch, end - EDGE)
    assert invoke(50) == [], case.name
    freeze(patch, end)
    assert sorted(invoke(50)) == sorted([older, newer, foreign]), case.name
    assert invoke(50)[0] == older  # ordered by payment instant
    assert len(invoke(1)) == 1  # the pass is bounded by its limit


def remind(case, invoke, patch):
    from apps.shop import notices
    from apps.shop.models import ShopOrder, ShopSettings

    space, _, _ = spaces(case)
    ShopSettings.objects.update_or_create(makerspace=space, defaults={"first_reminder_days": 3,
                                                                       "second_reminder_days": 7})
    end = case.bounds[1]
    sent = []
    patch.setattr(notices, "buyer_notice", lambda row, event, marker=None: sent.append((row.pk, event, marker)))
    first = order(space, status=ShopOrder.Status.PAID, paid_at=end - 3 * DAY)
    for at, owed in ((end - EDGE, False), (end, True)):
        freeze(patch, at)
        assert invoke(first.pk) is owed, (at, case.name)
    assert ShopOrder.objects.get(pk=first.pk).reminders_sent == 1
    assert sent == [(first.pk, "shop_order_reminder", "reminder-1")], case.name
    freeze(patch, end + EDGE)
    assert invoke(first.pk) is False  # the second reminder waits seven elapsed days from payment
    assert ShopOrder.objects.get(pk=first.pk).reminders_sent == 1
    second = order(space, status=ShopOrder.Status.PAID, paid_at=end - 7 * DAY, reminders_sent=1)
    freeze(patch, end - EDGE)
    assert invoke(second.pk) is False
    freeze(patch, end)
    assert invoke(second.pk) is True
    assert ShopOrder.objects.get(pk=second.pk).reminders_sent == 2


_CASES = (("shop.tasks", "due_lapses", due_lapses), ("shop.tasks", "due_reminders", due_reminders),
          ("shop.tasks", "remind", remind))


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _CASES}
DATABASE_CASES = set(CASES)
