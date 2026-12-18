"""Watch availability rises inside the availability transaction; dispatch via F1."""

from django.utils.translation import gettext
from django.db import transaction
from django.db.models import F
from django.db.models import CharField, Value
from django.db.models.functions import Cast, Concat
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.accounts.bare_lookup import get_or_bare_404
from apps.audit.services import record
from apps.makerspaces.platform import feature_enabled
from apps.operations.reminder_types import ReminderMessage, ReminderSource, ReminderSubject
from apps.operations.reminder_consumer_queries import unfinished
from apps.presence.guard import require_active_member, MemberPresenceRequired, WaiverAcceptanceRequired
from .models_watch import InventoryWatch


def tenant_watches(space):
    return rbac.scope_verified_tenant(InventoryWatch.objects.all(), space)


@transaction.atomic
def subscribe(product, user):
    require_active_member(user, product.makerspace)
    if not product.makerspace.public_inventory_enabled:
        raise ValidationError({"detail": gettext("Public inventory is disabled.")})
    if not feature_enabled(product.makerspace, "inventory.notify_when_back"):
        from apps.makerspaces.guards import feature_off
        raise feature_off("inventory.notify_when_back", "Notify-me is turned off.")
    # Same lock as quantity writes: a return cannot slip between eligibility and watch.
    lock_makerspaces((product.makerspace_id,), role="write")
    products = rbac.scope_public_catalogue(
        type(product).objects.select_for_update(), product.makerspace,
    )
    product = get_or_bare_404(products, pk=product.pk, is_public=True, is_archived=False)
    from .notifications_p2 import public_availability, watch_audience_allowed
    if not watch_audience_allowed(user, product.makerspace, product.pk):
        from django.http import Http404
        raise Http404
    if not public_availability(product):
        raise ValidationError({"detail": gettext("Availability is not public for this item.")})
    if product.available_quantity > 0:
        raise ValidationError({"detail": gettext("This item is already available.")})
    watch, created = tenant_watches(product.makerspace).get_or_create(
        product=product, user=user, defaults={"makerspace": product.makerspace},
    )
    watch = tenant_watches(product.makerspace).select_for_update().get(pk=watch.pk)
    rearmed = not created and (watch.notified_at is not None or watch.ready_at is not None)
    if rearmed:
        watch.notified_at = watch.ready_at = None
        watch.created_at = timezone.now()
        watch.save(update_fields=["notified_at", "ready_at", "created_at"])
    if created or rearmed:  # a double click or retry is not a second subscription, so it is not a second audit entry
        record(user, "inventory.watch_subscribed", makerspace=product.makerspace, target=product)
    return watch


@transaction.atomic
def unsubscribe(product, user):
    require_active_member(user, product.makerspace)
    lock_makerspaces((product.makerspace_id,), role="write")
    removed, _ = tenant_watches(product.makerspace).filter(product=product, user=user).delete()
    if removed:  # deleting nothing changed nothing, so it leaves no audit entry
        record(user, "inventory.watch_unsubscribed", makerspace=product.makerspace, target=product)


def availability_rose(product, previous):
    from .notifications_p2 import public_availability

    if product.available_quantity <= 0:
        tenant_watches(product.makerspace).filter(product=product, notified_at__isnull=True).update(ready_at=None)
        return
    if (previous > 0 or not public_availability(product)
            or not feature_enabled(product.makerspace, "inventory.notify_when_back")):
        return
    # Latch only the first rise. No count or borrower identity enters the notification.
    tenant_watches(product.makerspace).filter(product=product, ready_at__isnull=True,
                                  notified_at__isnull=True).update(ready_at=timezone.now())


def watches(space):
    return rbac.scope_for_scheduled_work(
        InventoryWatch.objects.select_related("user", "product", "makerspace"),
        makerspace_id=space.pk,
    ).filter(ready_at__isnull=False, notified_at__isnull=True,
             product__is_public=True, product__is_archived=False, product__event_only=False,
             product__is_consumable=False, product__makerspace_id=F("makerspace_id"),
             product__available_quantity__gt=0).exclude(product__public_availability_mode="hidden")


def discover(space, now, limit, local_tz):
    rows = unfinished(watches(space), space, "inventory.back_available", "available",
                      Concat(Cast("pk", CharField()), Value(":"), Cast("ready_at", CharField())))
    for row in rows.order_by("ready_at", "pk")[:limit]:
        yield ReminderSubject(row.reminder_subject, "available", row.ready_at)


def current(space, reminder, *, lock=False):
    pk, ready = reminder.subject.split(":", 1)
    rows = watches(space)
    if lock:
        rows = rows.select_for_update(of=("self",))
    return rows.filter(pk=pk, ready_at=ready).first()


def build(space, reminder, now, local_tz):
    from .notifications_p2 import watch_audience_allowed

    row = current(space, reminder)
    if row is None or row.ready_at != reminder.due_at:
        return None
    try:
        require_active_member(row.user, space)
    except (MemberPresenceRequired, WaiverAcceptanceRequired):
        return None
    if not watch_audience_allowed(row.user, space, row.product_id):
        return None
    return ReminderMessage(row.product.name, "available", "An item you follow is available again.")


@transaction.atomic
def dispatch(space, reminder, message, now, local_tz):
    lock_makerspaces((space.pk,), role="write", for_pii=True)
    row = current(space, reminder, lock=True)
    if row is None:
        return None

    # eligible_watch reloads source, membership and opt-out state at delivery;
    # keep one source-backed intent instead of a second lifecycle fan-out.
    row.notified_at = now
    row.save(update_fields=["notified_at"])
    from .notifications_p2 import notify_watch
    result = notify_watch(row, message)
    if result is None or not result.scheduled:
        raise RuntimeError("Inventory watch intent could not be persisted.")
    record(None, "inventory.watch_notified", makerspace=space, target=row.product)
    # The reminder protocol's None result means a durable intent was dispatched;
    # delivered_counts would incorrectly claim provider acknowledgement here.
    return None


SOURCE = ReminderSource("inventory.back_available", "public_inventory", discover, build,
                        "inventory.notify_when_back", dispatch)
