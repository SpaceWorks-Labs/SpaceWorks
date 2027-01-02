"""Capture working content once. Public operational edits copy publication only."""

from django.utils.translation import gettext
import json
from copy import deepcopy
from datetime import datetime
from rest_framework.exceptions import ValidationError
from apps.makerspaces.public_page_markdown import rendering_policy, validate_markdown
from apps.makerspaces.public_page_contract import empty_document, reference_slots
from .models_website_revisions import EventPageRevision, EventPageRevisionAsset, EventPageRevisionMember


RECENT_REVISIONS = 20
MAX_IMAGES = 100


def require_image_capacity(count):
    if count > MAX_IMAGES:
        from .contributions.errors import ProgrammeError
        raise ProgrammeError("website_image_limit", gettext("A page may have at most 100 images."), status=400)


def draft_asset_ids(page):
    editorial, _ = reference_slots(page.editorial_document or empty_document("event"))
    return set(editorial.values()) | set(page.sections.filter(is_working=True, asset__isnull=False)
                                          .values_list("asset_id", flat=True))


def published_asset_ids(page):
    if not page.published_revision_id:
        return set()
    return set(EventPageRevisionAsset.objects.filter(revision_id=page.published_revision_id)
               .values_list("asset_id", flat=True))


def prune_history_locked(page, *, actor=None):
    """The caller holds the page lock; current snapshots and session identities stay pinned."""
    from django.db import connection, transaction
    from apps.audit.services import record

    keep = set(page.revisions.order_by("-created_at", "-pk").values_list("pk", flat=True)[:RECENT_REVISIONS])
    keep.update((page.draft_revision_id, page.published_revision_id))
    keep.discard(None)
    old_ids = list(page.revisions.exclude(pk__in=keep).order_by("created_at", "pk").values_list("pk", flat=True)[:100])
    if not old_ids:
        return
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('app.allow_immutable_delete', true)")
        previous = cursor.fetchone()[0] or ""
        cursor.execute("SELECT set_config('app.allow_immutable_delete', 'on', true)")
        page.revisions.filter(pk__in=old_ids).delete()
        cursor.execute("SELECT set_config('app.allow_immutable_delete', %s, true)", [previous])
        record(actor, "event.website_revisions_pruned", makerspace=page.makerspace, target=page,
               meta={"revision_ids": [str(pk) for pk in old_ids]})


def working_document(page):
    from .website_projection import project_page
    document = project_page(page.event or page.series, page, snapshot=False)
    document.pop("assets", None)
    # timezone_name is read-side context (line-web-02-r4 F2), never part of a snapshot document or its digest.
    for key in ("revision", "released", "inherited", "draft_revision_id", "published_revision_id", "delay_targets",
                "timezone_name"):
        document.pop(key, None)
    for group in ("sections", "sessions"):
        for row in document[group]:
            for key in ("image_url", "image_alt_text", "effective_starts_at", "effective_ends_at"):
                row.pop(key, None)
            row["body_rendering"] = rendering_policy(row["body"])
    document["editorial_document"] = deepcopy(page.editorial_document or empty_document("event"))
    return document


def append_snapshot(page, *, actor=None, document=None, anchor=None, source_revision=None, base_revision=None):
    from .website_projection import window
    if document is None:
        document = working_document(page)
    document = json.loads(json.dumps(document, default=lambda value: value.isoformat() if isinstance(value, datetime) else str(value)))
    assets = {f"section:{row['slug']}": row["asset_id"] for row in document["sections"] if row.get("asset_id") is not None}
    if source_revision is None:
        editorial_assets, members = reference_slots(document["editorial_document"])
    else:
        editorial = deepcopy(document["editorial_document"])
        for section in editorial["sections"]:
            if section["type"] == "team":
                section["payload"]["entries"] = [row for row in section["payload"]["entries"] if row["kind"] != "member"]
        editorial_assets, _ = reference_slots(editorial)
        members = {str(row.slot): row.profile_id for row in source_revision.member_references.all()}
    if members and source_revision is None:
        # Member editorial slots use the same typed references as other pages.
        from apps.makerspaces.models_profiles import MemberProfile
        from apps.makerspaces.public_profile_access import profile_is_public
        # Consent gates choosing a member, not re-saving one already chosen: an
        # unchanged (slot, profile) carries its typed reference forward, so a
        # reschedule or asset edit never fails because a profile went private.
        base = base_revision if base_revision is not None else page.draft_revision
        saved = {str(row.slot): row.profile_id for row in base.member_references.all()} if base else {}
        chosen = {pk for slot, pk in members.items() if saved.get(slot) != pk}
        profiles = {row.pk: row for row in MemberProfile.objects.filter(pk__in=chosen).select_related(
            "membership__user", "membership__makerspace")}
        if any(not profile_is_public(profiles.get(pk)) for pk in chosen):
            raise ValidationError(gettext("Choose currently public member profiles."))
        for section in document["editorial_document"]["sections"]:
            if section["type"] == "team":
                for row in section["payload"]["entries"]:
                    if row["kind"] == "member":
                        row.pop("profile_id")
                        row["member_slot_id"] = row["id"]
    assets.update({f"editorial:{slot}": pk for slot, pk in editorial_assets.items()})
    if set(page.assets.filter(pk__in=assets.values()).values_list("pk", flat=True)) != set(assets.values()):
        raise ValidationError(gettext("Snapshot images must belong to this page."))
    revision = EventPageRevision.objects.create(
        page=page, document=document, source_anchor_start=anchor or window(page.event or page.series)[0], created_by=actor)
    EventPageRevisionAsset.objects.bulk_create([
        EventPageRevisionAsset(revision=revision, slot=slot, asset_id=pk) for slot, pk in assets.items()])
    EventPageRevisionMember.objects.bulk_create([
        EventPageRevisionMember(revision=revision, slot=slot, profile_id=pk) for slot, pk in members.items()])
    return revision


def save_draft(page, actor=None, base_revision=None):
    require_image_capacity(len(draft_asset_ids(page) | published_asset_ids(page)))
    page.draft_revision = append_snapshot(page, actor=actor, base_revision=base_revision)
    page.save(update_fields=["draft_revision"])
    prune_history_locked(page, actor=actor)
    return page.draft_revision


def validate_bodies(data, before):
    for group in ("sections", "sessions"):
        old = {row["slug"]: row for row in before[group]}
        by_identity = {str(row.get("session_id")): row for row in before[group]} if group == "sessions" else {}
        for row in data[group]:
            previous = by_identity.get(str(row["session_id"]), {}) if row.get("session_id") else old.get(row["slug"], {})
            if row["body"] != previous.get("body"):
                row["body"] = validate_markdown(row["body"], legacy_http=True)


def validate_snapshot_window(target, revision, *, inherited=False):
    from .website_projection import window
    start, end = window(target)
    anchor = revision.source_anchor_start
    from .website_revision_projection import snapshot_sessions
    for row in snapshot_sessions(revision, public=True):
        lo, hi = datetime.fromisoformat(row["starts_at"]), datetime.fromisoformat(row["ends_at"])
        if inherited:
            lo, hi = start + (lo - anchor), start + (hi - anchor)
        if not start <= lo < hi <= end:
            raise ValidationError(gettext("The window excludes sessions in the released website. Release a fitting draft or unrelease it first."))


def operational_snapshot(page, identity, minutes, actor, *, source_revision=None):
    # Copy the selected saved version and its typed references. An operational
    # delay must not re-admit editorial members whose consent has since changed.
    revision = source_revision if source_revision is not None else page.published_revision
    document = deepcopy(revision.document)
    for row in document["sessions"]:
        if row["session_id"] == str(identity):
            row["delay_minutes"] = minutes
    return append_snapshot(page, actor=actor, document=document, anchor=revision.source_anchor_start, source_revision=revision)


def refresh_owner_anchor(target, actor):
    from .website_copy import owner
    from .models_website import EventPage
    from .website_projection import window
    from .services_website import bump, audit
    page = EventPage.objects.select_for_update().filter(**owner(target)).first()
    if page and page.draft_revision_id and page.draft_revision.source_anchor_start != window(target)[0]:
        save_draft(page, actor)
        bump(page)
        audit(page, actor, "event.website_saved", revision=page.revision, reason="owner_anchor_changed")
