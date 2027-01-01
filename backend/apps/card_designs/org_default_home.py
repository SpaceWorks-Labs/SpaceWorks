"""An organisation's default member card lives in an owned space that is in use (decisions 2285, 2302).

It moves, with the pictures it uses, when its space stops being that: unlinked, archived, moved to
another server or about to be purged. A space that is archived or gone is never written to: its
pictures stay there and the new home gets copies. With no owned space in use it stays until one is.
"""
import json
import time
import uuid

from django.db import transaction
from django.db.models import F, Value
from django.db.models.functions import Greatest
from django.utils.translation import gettext_lazy
from rest_framework.exceptions import APIException

from apps.audit import services as audit
from apps.core.lock_order import lock_domain_parent, lock_makerspaces
from apps.evidence.storage import StorageUnavailable
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_runtime import assert_write_allowed

from .asset_library import _documents_mentioning
from .layout import asset_ids
from .models import CardDesign, CardDesignAsset, CardDesignRevision
from .storage import delete_quietly, get_bytes, put_bytes
from .stored_photo import claim_new_key, keep_photo


#: The pictures are copied while the space being closed, its organisation and the new home are locked: the callers
#: (unlink, archive, move, purge) hold those rows already. So a slow storage may take this long, then all is undone
#: with a 503. The check runs between pictures; one storage call ends after `apps.storage_clients.TRANSPORT`.
MOVE_SECONDS = 20


class DesignFilesUnavailable(APIException):
    status_code = 503
    default_detail = gettext_lazy("The card design's pictures could not be moved. Try again shortly.")
    default_code = "storage_unavailable"


def _count(space, delta):
    """Counted, never refused: a full space must not block an unlink or a purge."""
    Makerspace.objects.filter(pk=space.pk).update(storage_bytes_used=Greatest(F("storage_bytes_used") + delta, Value(0)))


def _move(row, target, *fields, leaving_closed):
    row.makerspace = target
    if leaving_closed:
        _save_leaving_closed(row, fields)
    else:
        row.save(update_fields=["makerspace", *fields])


def _save_leaving_closed(row, fields):
    """The only write a closed, moved-out or purged space sees: the card's row leaves it. No writer can be admitted
    there, so the write tracker names this function, and only for such a move."""
    row.save(update_fields=["makerspace", *fields])


def _record_move(actor, design, source, target, organization_id, pictures):
    """The action and the meta are written out here: an export refuses to run while it cannot read an audit call."""
    audit.record(actor, "card_design.org_default_moved", makerspace=target, target=design,
                 meta={"design_id": design.pk, "organization_id": organization_id,
                       "from_makerspace_id": source.pk, "to_makerspace_id": target.pk, "pictures": pictures})


def _record_in_closed_space(*move):
    """A purge's last resort moved the card into a closed space: its record goes there. Named to the write tracker."""
    _record_move(*move)


def _carry(asset, source, target, *, shared, purging):
    """Give the target the picture. An unshared one moves with its id, so saved versions still resolve; a picture
    the old space also uses is copied under a new id. -> the new id when it changed."""
    data = get_bytes(asset.object_key)
    if data is None:  # its file is already gone: the design shows the placeholder, as before
        return None
    asset_id = uuid.uuid4() if shared else asset.asset_id
    key = f"card-assets/{target.pk}/{uuid.uuid4().hex}"
    claim_new_key(key)  # the callers can still undo everything after this: then the sweep deletes the copy
    put_bytes(key, data, asset.content_type)
    keep_photo(key)
    _count(target, len(data))
    if shared:
        CardDesignAsset.objects.create(
            asset_id=asset_id, makerspace=target, kind=asset.kind, object_key=key, content_type=asset.content_type,
            size_bytes=len(data), sha256=asset.sha256, width_px=asset.width_px, height_px=asset.height_px,
            mean_colour=asset.mean_colour, ready=True, uploaded_by=asset.uploaded_by)
        return str(asset_id)
    old_key, size = asset.object_key, asset.size_bytes
    asset.object_key = key
    _move(asset, target, "object_key", leaving_closed=purging)
    if not purging:  # the count of a space about to be purged goes with the space
        _count(source, -size)
    transaction.on_commit(lambda: delete_quietly(old_key), robust=True)
    return None


def _rewrite(document, moved):
    if document is None:
        return None
    text = json.dumps(document)
    for old, new in moved.items():
        text = text.replace(old, new)
    return json.loads(text)


def _lock_organization(organization_id):
    """The same lock link changes take, before the design or the spaces are read: the changed space's root,
    the organisation, the roots of the holder and the new home, then the design. Two space changes then cannot
    each decide on the other's old state."""
    from apps.organizations.models import Organization
    Organization.objects.select_for_update().filter(pk=organization_id).first()


@transaction.atomic
def rehome(actor, organization_id, *, leaving=None):
    """Keep the default card in an owned space that is in use. `leaving` is a space about to be purged."""
    from apps.tenant_migration.cutover import has_active_migrated_out_handoff
    from apps.tenant_rls.context import bind

    from .org_default import is_in_use, owned_space_ids
    with bind(None):
        _lock_organization(organization_id)
        rows = CardDesign.objects.filter(organization_id=organization_id, domain="member_cards", event__isnull=True)
        holder = rows.values_list("makerspace_id", flat=True).first()
        if holder is None:
            return None
        ids = [space_id for space_id in owned_space_ids(organization_id) if space_id != leaving]
        spaces = Makerspace.objects.in_bulk(ids)
        owned = [spaces[i] for i in ids if i in spaces]
        target = next((space for space in owned if is_in_use(space)), None)
        if target is None and leaving == holder:  # a purge deletes it otherwise: any owned space still here
            target = next((space for space in owned if not has_active_migrated_out_handoff(space.pk)), None)
        # Both space roots, then the design. `lock_only`: the holder may be closed. No personal data is written
        # here, so no privacy fence: the caller already holds a space row, and a fence may not follow one.
        design = lock_domain_parent({holder, target.pk if target else holder}, rows, role="lock_only",
                                    pii_tenants=()).first()
        if design is None or target is None or target.pk == holder:
            return design
        source = design.makerspace
        purging = leaving == source.pk
        writes_source = not purging and is_in_use(source)
        # No file moves while a space is being exported or moved.
        for space_id in sorted({target.pk, source.pk} if writes_source else {target.pk}):
            assert_write_allowed(space_id)
        lock_makerspaces((target.pk,), role="write" if is_in_use(target) else "lock_only", serialize=True,
                         pii_tenants=())
        if writes_source:  # the design row leaves this space: a write there too (its row is already held)
            lock_makerspaces((source.pk,), role="write", pii_tenants=())
        documents = [design.document, design.published_document,
                     *CardDesignRevision.objects.filter(design=design).values_list("document", flat=True)]
        used = set().union(*(asset_ids(document) for document in documents if document))
        # First: it no longer counts as the old space's use.
        _move(design, target, "updated_at", leaving_closed=not writes_source)
        renamed, pictures, ends = {}, 0, time.monotonic() + MOVE_SECONDS
        try:
            for asset in CardDesignAsset.objects.select_for_update().filter(
                    makerspace=source, asset_id__in=used, ready=True):
                if time.monotonic() > ends:
                    raise StorageUnavailable("The pictures take too long to move.")
                old_id = str(asset.asset_id)
                shared = not purging and (not writes_source or bool(_documents_mentioning(source, asset.asset_id)))
                new_id = _carry(asset, source, target, shared=shared, purging=purging)
                pictures += 1
                if new_id:
                    renamed[old_id] = new_id
        except StorageUnavailable as exc:
            raise DesignFilesUnavailable from exc
        if renamed:  # saved versions are append-only and keep the old ids
            design.document = _rewrite(design.document, renamed)
            design.published_document = _rewrite(design.published_document, renamed)
            design.save(update_fields=["document", "published_document", "updated_at"])
        record = _record_move if is_in_use(target) else _record_in_closed_space
        record(actor, design, source, target, organization_id, pictures)
    return design


@transaction.atomic
def follow_space_use(actor, makerspace_id):
    """A space stopped or started being in use: its organisation's default follows, in the same transaction."""
    from apps.tenant_rls.context import bind

    from .org_default import in_use_space_ids, owner_organization_id
    with bind(None):
        organization_id = owner_organization_id(makerspace_id)
        if organization_id is None:
            return
        _lock_organization(organization_id)
        holder = CardDesign.objects.filter(
            organization_id=organization_id, domain="member_cards", event__isnull=True,
        ).values_list("makerspace_id", flat=True).first()
    # A holder still in use keeps it: a space coming back does not pull the design back.
    if holder and holder not in in_use_space_ids(organization_id):
        rehome(actor, organization_id)


def rehome_before_purge(actor, makerspace_id):
    """Inside the purge, before anything is collected or deleted."""
    organizations = list(CardDesign.objects.filter(
        makerspace_id=makerspace_id, organization__isnull=False, domain="member_cards",
        event__isnull=True).values_list("organization_id", flat=True))
    for organization_id in organizations:
        rehome(actor, organization_id, leaving=makerspace_id)
