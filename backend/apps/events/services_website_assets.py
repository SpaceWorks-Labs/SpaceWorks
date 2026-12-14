"""Private asset writes share the durable quota/copy/cleanup boundary."""

from django.utils.translation import gettext
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.makerspaces import website_assets
from apps.makerspaces.event_asset_transaction import event_asset_transaction

from .event_permissions import EDIT_DETAILS
from .models_website import EventPageAsset
from .services_website import audit, bump, locked_target, own_page
from .website_copy import owner
from .services_write_boundary import event_write
from .website_preparation import prepared_page_write, prepared_copies


@prepared_page_write
def upload_asset(target, *, actor, file, alt_text, replace_id=None, revision=None):
    if not isinstance(alt_text, str) or not alt_text.strip() or len(alt_text) > 200:
        raise ValidationError({"alt_text": gettext("Provide an image description of at most 200 characters.")})
    from .website_preparation import prepared_page_id
    return event_asset_transaction(lambda copies: _upload_asset(
        target, actor=actor, file=file, alt_text=alt_text, replace_id=replace_id,
        revision=revision, copies=copies), page_id=prepared_page_id())


@event_write
def _upload_asset(target, *, actor, file, alt_text, replace_id, revision, copies):
    """One locked pass of the Pages reserve/replay engine under the programme fences."""
    with prepared_copies(target):
        return _upload_asset_locked(target, actor, file, alt_text, replace_id, revision, copies)


def _upload_asset_locked(target, actor, file, alt_text, replace_id, revision, copies):
    target, actor = locked_target(target, actor, EDIT_DETAILS)
    copies.watch("target", target)
    from .website_projection import project
    if revision is not None and revision != project(target)["revision"]:
        raise ValidationError({"revision": gettext("The page changed. Reload before uploading.")})
    remapped = {}
    page = own_page(target, copies, asset_map=remapped)
    old = get_object_or_404(page.assets, pk=remapped.get(replace_id, replace_id)) if replace_id else None
    from apps.makerspaces.website_asset_journal import pending_count
    from .website_revisions import draft_asset_ids, published_asset_ids, require_image_capacity
    draft, published = draft_asset_ids(page), published_asset_ids(page)
    if old:
        draft.discard(old.pk)
    require_image_capacity(len(draft | published) + pending_count(page, exclude_ids=copies.journal_ids) + 1)
    key, size = website_assets.upload(file, module="events", page=page, copies=copies)
    asset = EventPageAsset.objects.create(page=page, object_key=key,
                                           size_bytes=size, alt_text=alt_text)
    if old:
        page.sections.filter(asset=old).update(asset=asset)
        _replace_editorial_asset(page, old.pk, asset.pk)
    from .website_revisions import save_draft
    save_draft(page, actor)
    bump(page, target)
    if copies.phase == "finalize":
        audit(page, actor, "event.website_asset_saved", revision=page.revision, asset_id=asset.pk,
              replaced_asset_id=old.pk if old else None, size_bytes=asset.size_bytes)
    return asset


def _replace_editorial_asset(page, old_id, new_id):
    """The "Replace image" action also swaps typed editorial slots: cover and gallery items."""
    from copy import deepcopy
    editorial = deepcopy(page.editorial_document)
    if not editorial:
        return
    if editorial.get("cover_asset_id") == old_id:
        editorial["cover_asset_id"] = new_id
    for section in editorial.get("sections", []):
        if section["type"] == "gallery":
            for item in section["payload"]["items"]:
                if item["asset_id"] == old_id:
                    item["asset_id"] = new_id
    if editorial != page.editorial_document:
        page.editorial_document = editorial
        page.save(update_fields=["editorial_document"])


@event_write
def delete_asset(target, asset_id, *, actor):
    target, actor = locked_target(target, actor, EDIT_DETAILS)
    from .models_website import EventPage
    page = get_object_or_404(EventPage.objects.select_for_update(), **owner(target))
    asset = get_object_or_404(page.assets, pk=asset_id)
    if asset.eventpagerevisionasset_set.exists():
        raise ValidationError({"asset_id": gettext("Saved revisions retain this image.")})
    from apps.makerspaces.website_asset_journal import schedule
    job_id = schedule(asset)
    removed_id, size = asset.pk, asset.size_bytes
    asset.delete()
    from .website_revisions import save_draft
    save_draft(page, actor)
    bump(page, target)
    audit(page, actor, "event.website_asset_removed", revision=page.revision, asset_id=removed_id,
          replaced_asset_id=None, size_bytes=size)
    from apps.makerspaces.public_page_asset_cleanup import clean_object
    transaction.on_commit(lambda: clean_object(job_id), robust=True)


def schedule_occurrence_asset_cleanup(event):
    """Capture owned keys before recurrence deletes an occurrence's page graph."""
    from .website_asset_cleanup import schedule_page_cleanup
    from .models_website import EventPage
    for page in EventPage.objects.filter(event=event):
        schedule_page_cleanup(page)
