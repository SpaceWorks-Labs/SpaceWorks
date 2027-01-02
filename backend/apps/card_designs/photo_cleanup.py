"""Background clean-up as a job (#133, Q-I3): candidate first, the person decides.

The holder (or staff) asks for a clean-up of the card's current photo; the job writes
a candidate object; accepting replaces the photo and deletes the original, discarding
deletes the candidate. Nothing changes on the card until the person accepts.
"""
from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.core.lock_order import lock_audited_rows, lock_makerspace, lock_makerspaces
from apps.audit import services as audit
from apps.tenant_migration.gate_runtime import boundary_tenant_write

from .holders import spec_for
from .models import CardJob
from .stored_photo import store_new_photo
from .storage import StorageUnavailable, delete, get_bytes, put_bytes


def request(actor, kind, card):
    from . import segmentation
    from .jobs import enqueue
    if not segmentation.available():
        raise ValidationError({"detail": gettext("Photo clean-up is not set up on this server.")})
    source_key = getattr(card, "photo_object_key", "")
    if not source_key or not spec_for(kind).photo_bytes(card):
        raise ValidationError({"detail": gettext("Add a photo first.")})
    scope = {"member_card": "member_cards", "programme_card": "id_programme", "event_card": "event",
             "staff_card": "staff_cards"}[kind]
    job, _created = enqueue(actor, card.makerspace, CardJob.Kind.PHOTO_CLEANUP, scope=scope, targets=[card.pk],
                            params={"source_key": source_key}, revision=f"{kind}:{card.pk}:{source_key}")
    return job


def run_cleanup(job):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(job.makerspace_id)
    from . import segmentation
    from .jobs import holder_kind
    kind = holder_kind(job)
    spec = spec_for(kind)
    card = spec.model().objects.filter(pk=job.targets[0], makerspace_id=job.makerspace_id).first()
    source_key = job.params.get("source_key")
    data = spec.photo_bytes(card) if card and source_key and source_key == card.photo_object_key else None
    if not data:
        return False
    key = f"card-jobs/{job.makerspace_id}/{job.pk}/candidate.png"
    put_bytes(key, segmentation.remove_background(data), "image/png")
    job.parts = [key]
    return True


def _candidate(job):
    if (job.kind != CardJob.Kind.PHOTO_CLEANUP or job.state != CardJob.State.SUCCEEDED
            or not job.result_key or job.params.get("candidate_consumed")):
        raise ValidationError({"detail": gettext("No cleaned photo is waiting.")})
    return job.result_key


class CardPhotoChanged(APIException):
    status_code = 409

    def __init__(self):
        super().__init__({"code": "card_photo_changed", "detail": gettext("The original photo has changed.")})


@transaction.atomic
def _ready(kind, card, job):
    """Lock and check the card and the candidate; -> (card, job, candidate key)."""
    lock_makerspace(card.makerspace_id, role="write", no_key=True)
    card = type(card).objects.select_for_update().get(pk=card.pk, makerspace_id=card.makerspace_id)
    job = CardJob.objects.select_for_update().get(pk=job.pk, makerspace_id=card.makerspace_id)
    key = _candidate(job)
    if job.result_expires_at and job.result_expires_at <= timezone.now():
        raise ValidationError({"detail": gettext("No cleaned photo is waiting.")})
    if not card.photo_object_key or job.params.get("source_key") != card.photo_object_key:
        raise CardPhotoChanged()
    return card, job, key


def accept(actor, kind, card, job):
    """Storage runs with no row lock; the card and the candidate are checked again before the swap."""
    with boundary_tenant_write(card.makerspace_id):
        checked, _job, key = _ready(kind, card, job)
        source = checked.photo_object_key
        data = get_bytes(key)
        if data is None:
            raise ValidationError({"detail": gettext("No cleaned photo is waiting.")})
        if kind == "member_card":
            from apps.makerspaces.member_card_storage import _final_key
            new_key = _final_key(checked.makerspace_id)
        else:
            from .photos import final_key
            new_key = final_key(checked)
        prepared = store_new_photo(data, new_key, checked.makerspace_id)
        with transaction.atomic():
            card, job, again = _ready(kind, card, job)
            if again != key or card.photo_object_key != source:
                raise CardPhotoChanged()
            if kind == "member_card":
                from apps.makerspaces.member_card_storage import replace_photo_bytes
                replace_photo_bytes(actor, card, data, prepared=prepared)
            else:
                from .photos import attach_bytes
                attach_bytes(actor, kind, card, data, consent=True, is_upload=False, prepared=prepared)
            audit.record(actor, "card.photo_cleanup_accepted", makerspace=card.makerspace, target=card,
                         meta={"card_id": card.pk, "job_id": job.pk})
            job.params = {**job.params, "candidate_consumed": True}
            job.save(update_fields=["params"])
            transaction.on_commit(lambda: _delete_consumed_candidate(job.pk, key), robust=True)


def _delete_consumed_candidate(job_id, key):
    """Storage runs with no lock: the candidate is already marked consumed, so nothing else can take it, and a
    repeated delete is harmless. A crash or a storage failure leaves result_key for the expired-job sweep."""
    rows = CardJob.objects.filter(pk=job_id, result_key=key, params__candidate_consumed=True)
    space_id = rows.values_list("makerspace_id", flat=True).first()
    if space_id is None:
        return
    # The boundary checks the space's gate and holds it through the delete, with no row lock.
    with boundary_tenant_write(space_id):
        try:
            delete(key)
        except StorageUnavailable:
            return  # The expired-job sweep still owns this object.
        with transaction.atomic():
            job = lock_audited_rows(rows, role="write").first()
            if job is not None:
                job.result_key, job.result_size = "", 0
                job.save(update_fields=["result_key", "result_size"])


@transaction.atomic
def discard(actor, job):
    lock_makerspaces((job.makerspace_id,), role="write")
    job = CardJob.objects.select_for_update().get(pk=job.pk)
    key = _candidate(job)
    job.params = {**job.params, "candidate_consumed": True}
    job.save(update_fields=["params"])
    audit.record(actor, "card.photo_cleanup_discarded", makerspace=job.makerspace, target=job,
                 meta={"job_id": job.pk, "holder_kind": job.scope})
    transaction.on_commit(lambda: _delete_consumed_candidate(job.pk, key), robust=True)
