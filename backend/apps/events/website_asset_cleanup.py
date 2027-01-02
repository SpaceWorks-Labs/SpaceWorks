"""Retire unused event assets after pruning superseded website history."""

from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from apps.audit.services import record
from apps.core.lock_order import lock_domain_parent
from apps.makerspaces import website_assets
from apps.makerspaces.website_asset_journal import schedule
from apps.makerspaces.public_page_asset_cleanup import clean_object
from .models_website import EventPage


def schedule_page_cleanup(page):
    """Call before deleting an owned page graph, inside its deletion transaction."""
    for asset in page.assets.all():
        if not website_assets.owns(asset.object_key, "events", page.makerspace_id, page.pk, asset=asset):
            continue
        job_id = schedule(asset)
        transaction.on_commit(lambda pk=job_id: clean_object(pk), robust=True)


@transaction.atomic
def collect_unattached(page_id):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    from .models import Event, EventSeries
    initial = EventPage.objects.filter(pk=page_id).first()
    if initial is None:
        return 0
    assert_write_allowed(initial.makerspace_id)
    # Website writes and cleanup share makerspace -> series -> occurrence -> page.
    tenants = (initial.makerspace_id,)
    if initial.event_id:
        from .services_core import lock_event_parent
        seed = Event.objects.only("makerspace_id", "series_id").filter(
            pk=initial.event_id, makerspace_id=initial.makerspace_id,
        ).first()
        if seed is None:
            return 0
        owner = lock_event_parent(seed, strength="update").first()
    else:
        owner = lock_domain_parent(tenants, EventSeries.objects.all(), role="write", strength="update").filter(pk=initial.series_id).first()
    if owner is None:
        return 0
    page = EventPage.objects.select_for_update().filter(pk=page_id, makerspace_id=initial.makerspace_id,
        event_id=initial.event_id, series_id=initial.series_id).first()
    if page is None:
        return 0
    from .website_revisions import draft_asset_ids, prune_history_locked

    prune_history_locked(page)
    removed = []
    eligible = page.assets.filter(created_at__lte=timezone.now() - timedelta(hours=24),
                                 eventpagerevisionasset__isnull=True, eventpagesection__isnull=True).exclude(
                                     pk__in=draft_asset_ids(page))
    # The limit counts files removed: files this page does not own stay, and must not hold back the ones after them.
    for asset in eligible.order_by("pk"):
        if len(removed) >= 50:
            break
        if not website_assets.owns(asset.object_key, "events", page.makerspace_id, page.pk, asset=asset):
            continue
        job_id = schedule(asset)
        removed.append({"asset_id": asset.pk, "size_bytes": asset.size_bytes})
        asset.delete()
        transaction.on_commit(lambda pk=job_id: clean_object(pk), robust=True)
    if removed:
        from .services_website import bump
        bump(page)
        record(None, "event.website_unattached_assets_removed", makerspace=page.makerspace,
               target=page, meta={"count": len(removed), "assets": removed, "revision": page.revision})
    return len(removed)
