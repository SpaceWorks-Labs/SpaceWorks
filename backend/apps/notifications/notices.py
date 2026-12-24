"""The space notice board: post, edit, remove, dismiss, and what each reader may see (decision 980).

Gated by the `notifications` module and the `notifications.notice_board` capability (404 when either is off, the
data is kept). Staff need `manage_members`. Every state change emits an audit entry carrying ids and flags only,
never the notice text. A notice is never deleted: "remove" stamps who and when, so the history list stays complete.
"""
import logging

from django.db import transaction
from django.http import Http404
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.guards import feature_off, module_off, require_module_locked
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.notifications import notice_units
from apps.notifications.models_notices import SpaceNotice, SpaceNoticeDismissal

logger = logging.getLogger(__name__)

FEATURE = "notifications.notice_board"
EDITABLE = ("title", "body", "link_url", "link_label", "pinned", "audience", "starts_at", "ends_at")


def board_on(space):
    return module_enabled(space, "notifications") and feature_enabled(space, FEATURE)


def require_board(space):
    if not module_enabled(space, "notifications"):
        raise module_off("notifications")
    if not feature_enabled(space, FEATURE):
        raise feature_off(FEATURE)
    return space


def live_q(now):
    """Posted, started, not ended, not removed."""
    return Q(removed_at__isnull=True, starts_at__lte=now) & (Q(ends_at__isnull=True) | Q(ends_at__gt=now))


def live_q_rows(space, now):
    """The space's live notices (posted, started, not ended, not removed) as a queryset."""
    return SpaceNotice.objects.filter(makerspace=space).filter(live_q(now))


def public_notices(space, now=None):
    """The notices anyone may read on the public page: live, audience `public`."""
    if not board_on(space):
        return SpaceNotice.objects.none()
    now = now or timezone.now()
    return SpaceNotice.objects.filter(makerspace=space, audience=SpaceNotice.Audience.PUBLIC, unit__isnull=True
                                      ).filter(live_q(now))


def member_notices(space, user, now=None):
    """A member's board: every live notice for the space or their unit they have not dismissed, pinned first."""
    if not board_on(space):
        return SpaceNotice.objects.none()
    now = now or timezone.now()
    gone = SpaceNoticeDismissal.objects.filter(user=user, makerspace=space).values("notice_id")
    return notice_units.for_reader(live_q_rows(space, now), user, space).exclude(pk__in=gone)


def _validate(values, *, now, current=None):
    starts = values.get("starts_at", current.starts_at if current else now)
    ends = values.get("ends_at", current.ends_at if current else None)
    if ends is not None and ends <= starts:
        raise ValidationError({"ends_at": gettext("The notice must end after it starts.")})
    label = values.get("link_label", current.link_label if current else "")
    url = values.get("link_url", current.link_url if current else "")
    if label and not url:
        raise ValidationError({"link_label": gettext("Add a link before giving it a label.")})


def _staff_space(actor, space_id):
    space = require_module_locked(space_id, "notifications")
    require_board(space)
    if not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk):
        raise PermissionDenied()
    return space


def _locked_notice(actor, space, notice_id):
    notice = SpaceNotice.objects.select_for_update().filter(pk=notice_id, makerspace=space).first()
    if notice is None:
        raise Http404
    notice_units.require_editable(actor, space, notice)
    return notice


def post(actor, space_id, values):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        now = timezone.now()
        unit = notice_units.for_post(actor, space, values.get("unit"), values.get("audience"))
        values = {key: values[key] for key in EDITABLE if key in values}
        values.setdefault("starts_at", now)
        _validate(values, now=now)
        notice = SpaceNotice.objects.create(makerspace=space, unit=unit, created_by=actor, updated_by=actor, **values)
        audit.record(actor, "notice.posted", makerspace=space, target=notice, meta={
            "notice_id": notice.pk, "unit_id": notice.unit_id, "audience": notice.audience, "pinned": notice.pinned,
            "starts_at": notice.starts_at.isoformat(),
            "ends_at": notice.ends_at.isoformat() if notice.ends_at else None,
        })
        _announce_if_due(actor, space, notice, now)
    return notice


def update(actor, space_id, notice_id, values):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        notice = _locked_notice(actor, space, notice_id)
        if notice.removed_at is not None:
            raise ValidationError({"detail": gettext("A removed notice cannot be edited.")})
        now = timezone.now()
        values = {key: values[key] for key in EDITABLE if key in values}
        _validate(values, now=now, current=notice)
        notice_units.check_audience(notice, values.get("audience"))
        moved = sorted(key for key, value in values.items() if getattr(notice, key) != value)
        if not moved:
            return notice
        for key in moved:
            setattr(notice, key, values[key])
        notice.updated_by = actor
        notice.save(update_fields=[*moved, "updated_by", "updated_at"])
        audit.record(actor, "notice.updated", makerspace=space, target=notice,
                     meta={"notice_id": notice.pk, "fields": moved})
        if "pinned" in moved or "starts_at" in moved:  # pinned now, or moved to start now: announce once if due
            _announce_if_due(actor, space, notice, now)
    return notice


def remove(actor, space_id, notice_id):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        notice = _locked_notice(actor, space, notice_id)
        if notice.removed_at is not None:
            return notice
        notice.removed_at, notice.removed_by = timezone.now(), actor
        notice.save(update_fields=["removed_at", "removed_by", "updated_at"])
        audit.record(actor, "notice.removed", makerspace=space, target=notice, meta={"notice_id": notice.pk})
    return notice


def dismiss(user, space, notice_id):
    """One member hides one notice for themselves. Idempotent; a notice they cannot see is a 404."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space.pk), transaction.atomic():
        space = require_module_locked(space.pk, "notifications")
        require_board(space)
        notice = notice_units.for_reader(readable_live(space), user, space).filter(pk=notice_id).first()
        if notice is None:
            raise Http404
        row, created = SpaceNoticeDismissal.objects.get_or_create(
            notice=notice, user=user, defaults={"makerspace": space})
        if created:
            audit.record(user, "notice.dismissed", makerspace=space, target=notice, meta={"notice_id": notice.pk})
    return row


def _announce_if_due(actor, space, notice, now, *, system=False):
    """Tell active members about a freshly pinned, already-live notice, once.

    Best effort in its own savepoint: a notification problem never undoes the post. It rides the existing member
    broadcast envelope, so it respects the `membership.broadcasts` switch, each member's channel preferences and
    quiet hours; with that switch off the notice still shows on the board and nothing is sent.
    `system=True` is the go-live sweep's fallback (decision 2075): the space itself announces to all its members,
    with no person as sender or audit actor, when the poster is gone or no longer manages members.
    """
    if (not notice.pinned or notice.announced_at is not None or notice.starts_at > now
            or notice.removed_at is not None or (notice.ends_at is not None and notice.ends_at <= now)):
        return
    if not (module_enabled(space, "membership") and feature_enabled(space, "membership.broadcasts")):
        return
    if system:
        actor = None
    elif actor is None or not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk):
        return
    try:
        with transaction.atomic():
            from apps.makerspaces.notifications_p2_broadcasts import notify_broadcast
            from apps.notifications.broadcasts import segment_members
            from apps.notifications.models_broadcasts import MemberBroadcast
            members = notice_units.recipients(segment_members(space, {}, actor=actor), notice)
            ids = members.order_by("user_id").values_list("user_id", flat=True)
            broadcast = MemberBroadcast.objects.create(
                makerspace=space, created_by=actor, title=notice.title,
                body=notice.body or gettext("A new notice was pinned on the space board."))
            recipient_count = 0
            for user_id in ids.iterator(chunk_size=500):
                if system:
                    notify_broadcast(broadcast, user_id=user_id, segment={}, space_authority=True)
                else:
                    notify_broadcast(broadcast, user_id=user_id, segment={})
                recipient_count += 1
            notice.announced_at = now
            notice.save(update_fields=["announced_at"])
            audit.record(actor, "notice.announced", makerspace=space, target=notice,
                         meta={"notice_id": notice.pk, "recipient_count": recipient_count})
    except Exception:  # noqa: BLE001 - a notification failure must not undo the post
        notice.announced_at = None
        logger.warning("space_notice_announce_failed", extra={"notice_id": notice.pk}, exc_info=True)


def readable_live(space, now=None):
    """Every live notice of the space; pass it through `notice_units.for_reader` (dismissal only hides it from the list, never from a direct read)."""
    if not board_on(space):
        return SpaceNotice.objects.none()
    return SpaceNotice.objects.filter(makerspace=space).filter(live_q(now or timezone.now()))


def set_image(actor, space_id, notice_id, file, alt_text):
    """Attach a picture through the page builder's own private image pipeline (decision 980).

    `public_page_assets.upload` does the work: size and pixel limits, EXIF-stripping WebP normalisation, the
    per-space upload cap and storage charge, the durable cleanup journal. It runs OUTSIDE any transaction of ours
    (it owns durable ones) and needs page-editing authority, so staff who may post notices but not edit the page
    get that refusal. A failure after the upload only leaves an unreferenced asset the page builder collects.
    """
    from apps.makerspaces import public_page_assets
    from apps.makerspaces.public_page_adapters import adapter
    from apps.makerspaces.public_page_errors import PageConflict

    space = _checked_space(actor, space_id)
    current = SpaceNotice.objects.filter(pk=notice_id, makerspace=space, removed_at__isnull=True).first()
    if current is None:
        raise Http404  # refuse before any bytes are read
    notice_units.require_editable(actor, space, current)
    typed = adapter("makerspace")
    for attempt in (1, 2):
        page = typed.page.objects.filter(**typed.lookup(space)).first()
        try:
            result = public_page_assets.upload("makerspace", space.pk, actor=actor, version=page.version if page else 0,
                                               file=file, alt_text=alt_text)
            break
        except PageConflict:
            if attempt == 2:
                raise
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space.pk), transaction.atomic():
        space = _staff_space(actor, space.pk)
        notice = _locked_notice(actor, space, notice_id)
        if notice.removed_at is not None:
            raise ValidationError({"detail": gettext("A removed notice cannot be edited.")})
        notice.image_asset_id, notice.image_alt, notice.updated_by = result["asset"]["id"], alt_text.strip(), actor
        notice.save(update_fields=["image_asset", "image_alt", "updated_by", "updated_at"])
        audit.record(actor, "notice.image_set", makerspace=space, target=notice,
                     meta={"notice_id": notice.pk, "asset_id": result["asset"]["id"]})
    return notice


def clear_image(actor, space_id, notice_id):
    """Detach the picture. The asset becomes unreferenced and the page builder's sweep frees its bytes and quota."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = _staff_space(actor, space_id)
        notice = _locked_notice(actor, space, notice_id)
        if notice.image_asset_id is None:
            return notice
        asset_id = notice.image_asset_id
        notice.image_asset, notice.image_alt, notice.updated_by = None, "", actor
        notice.save(update_fields=["image_asset", "image_alt", "updated_by", "updated_at"])
        audit.record(actor, "notice.image_cleared", makerspace=space, target=notice,
                     meta={"notice_id": notice.pk, "asset_id": asset_id})
    return notice


def _checked_space(actor, space_id):
    """Cheap authority check before any bytes are read."""
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.filter(pk=space_id).first()
    if space is None:
        raise Http404
    require_board(space)
    if not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk):
        raise PermissionDenied()
    return space


def image_response(space, notice):
    """The picture's bytes, only for a notice the caller already may read (same gate as the notice itself)."""
    from apps.makerspaces import public_page_assets
    from apps.makerspaces.website_serving import private_image_response

    asset = notice.image_asset
    if asset is None or not public_page_assets.owns(asset, "makerspace", space.pk):
        raise Http404
    return private_image_response(asset.object_key)
