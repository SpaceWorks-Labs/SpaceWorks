"""Round 11 lane qz (decision 760), shape "shop stamps and event handover".

``archive_product``/``archive_variant``/``mark_ready``/``collect`` record the exact clock instant (``archived_at``,
``ready_at``, ``collected_at``), never a day, and a product archive stamps its live variants with the SAME instant.
``collect`` of an event-pickup order is the one decision among them: it is refused once the pickup event has ended
(``ends_at <= now``), so it flips at the stored instant at the New York day end and never at a local midnight.
Buyer notices and webhooks are stubbed; only the stored instants and the refusal are under test.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_probes import Entry, register
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_qz_07_census_D04 import make_event, shop_space_with_events

OK, NO, ALWAYS = "ok", "refused", ("ok", "ok", "ok")


def prepare(case):
    space = shop_space_with_events("stamp")
    return NS(case=case, end=case.bounds[1], space=space, actor=seed_world(case.now).actor)


def catalogue(ctx):
    from apps.shop.models import ShopProduct, ShopVariant
    token = uuid4().hex[:8]
    product = ShopProduct.objects.create(makerspace=ctx.space, name="Census " + token, slug="census-" + token)
    variant = ShopVariant.objects.create(makerspace=ctx.space, product=product, price=Decimal("10.00"))
    return product, variant


def reset_catalogue(ctx):
    from apps.shop.models import ShopProduct
    ShopProduct.objects.filter(makerspace=ctx.space).delete()


def archive_product(invoke, ctx, at):
    product, variant = catalogue(ctx)
    ctx.variant = variant
    return invoke(product, actor=ctx.actor)


def archive_product_after(ctx, at, outcome, value):
    assert value.archived_at == at and value.is_active is False, at
    ctx.variant.refresh_from_db()
    assert ctx.variant.archived_at == at and ctx.variant.is_active is False, at  # one instant for the whole product


def archive_variant(invoke, ctx, at):
    return invoke(catalogue(ctx)[1], actor=ctx.actor)


def archive_variant_after(ctx, at, outcome, value):
    assert value.archived_at == at and value.is_active is False, at


def order(ctx, **values):
    from apps.shop.models import ShopOrder
    values = {"status": ShopOrder.Status.PAID, **values}
    return ShopOrder.objects.create(makerspace=ctx.space, currency="INR", pickup_code="CENSUS42", **values)


def stub_messages(ctx):
    from apps.shop import notices, webhooks
    ctx.patch.setattr(notices, "buyer_notice", lambda *args, **kwargs: None)
    ctx.patch.setattr(webhooks, "order_webhook", lambda *args, **kwargs: None)


def reset_orders(ctx):
    from apps.shop.models import ShopOrder
    ShopOrder.objects.filter(makerspace=ctx.space).delete()


def mark_ready(invoke, ctx, at):
    stub_messages(ctx)
    return invoke(order(ctx), actor=ctx.actor)


def mark_ready_after(ctx, at, outcome, value):
    assert value.ready_at == at and value.status == "ready", at


def collect(invoke, ctx, at):
    from apps.shop.models import ShopOrder
    stub_messages(ctx)
    event = make_event(ctx.space, ctx.end, title="Pickup " + uuid4().hex[:6])
    return invoke(order(ctx, pickup_at=ShopOrder.Pickup.EVENT, pickup_event=event), actor=ctx.actor)


def collect_after(ctx, at, outcome, value):
    assert value.collected_at == at and value.status == "collected", at


def collect_refusals():
    from apps.shop.errors import ShopRefused
    return (ShopRefused,)


def table():
    return (
        Entry("shop.services_catalogue", "archive_product", prepare, reset_catalogue, archive_product, ALWAYS, (),
              after=archive_product_after),
        Entry("shop.services_catalogue", "archive_variant", prepare, reset_catalogue, archive_variant, ALWAYS, (),
              after=archive_variant_after),
        Entry("shop.services_orders", "mark_ready", prepare, reset_orders, mark_ready, ALWAYS, (),
              after=mark_ready_after),
        Entry("shop.services_orders", "collect", prepare, reset_orders, collect, (OK, NO, NO), collect_refusals(),
              after=lambda ctx, at, outcome, value: collect_after(ctx, at, outcome, value) if outcome == OK else None),
    )


CASES, DATABASE_CASES = register(table())
