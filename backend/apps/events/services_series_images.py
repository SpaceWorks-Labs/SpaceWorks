from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_domain_parent
from apps.events import event_authority
from apps.events.event_permissions import EDIT_DETAILS
from apps.events.models import EventSeries
from apps.events.staff_grant_locks import lock_authority
from apps.inventory import public_image_storage
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module_locked


def _editable_series(series, actor):
    locked = lock_domain_parent(
        (series.makerspace_id,), EventSeries.objects.all(), role="write", strength="update",
    ).get(pk=series.pk)
    locked.makerspace = require_module_locked(locked.makerspace_id, "events")
    actor = lock_authority(actor, locked)
    event_authority.require(actor, locked, EDIT_DETAILS)
    return locked, actor


@transaction.atomic
def update_image(series, actor, object_key):
    new_size = public_image_storage.object_size(object_key)
    locked, actor = _editable_series(series, actor)
    old_key = locked.image_key
    if object_key == old_key:
        return locked
    if public_image_storage.public_image_key_in_use(
        locked.makerspace_id, object_key, series_id=locked.pk
    ):
        raise ValidationError({"object_key": gettext("This image is already in use.")})
    limits.charge_upload(locked.makerspace, new_size or 0, object_key=object_key)
    if old_key:
        public_image_storage.release_public_image_on_commit(locked.makerspace, old_key)
    locked.image_key = object_key
    locked.save(update_fields=("image_key", "updated_at"))
    audit.record(
        actor, "event.series_image_updated", makerspace=locked.makerspace,
        target=locked, meta={"replaced_image": bool(old_key)},
    )
    return locked


@transaction.atomic
def remove_image(series, actor):
    locked, actor = _editable_series(series, actor)
    old_key = locked.image_key
    if not old_key:
        return locked
    locked.image_key = ""
    locked.save(update_fields=("image_key", "updated_at"))
    audit.record(
        actor, "event.series_image_removed", makerspace=locked.makerspace, target=locked
    )
    public_image_storage.release_public_image_on_commit(locked.makerspace, old_key)
    return locked
