"""Explicit resource configuration clone; authority and reservation history stay put."""

from django.utils.translation import gettext
from django.conf import settings
from django.db import transaction

from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused, SubmissionKey
from apps.makerspaces.claimed_copies import ClaimedCopies
from apps.makerspaces.resource_clone import clone_transaction, copy_fields
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from apps.makerspaces.resource_clone_extensions import copy_extensions

from . import booking_authority, storage
from .admission import require_feature
from .models import BookableSpace
from .clone_images import cover_image, prepare_images
from .services_bookings import _audit, _locked_space
from .services_rules import RULE_FIELDS
from .services_spaces import _canonical_form, _machine_type, _require_price_authority, _validate

COPY_FIELDS = frozenset({
    "name", "kind", "description", "capacity", "location", "custom_form",
    "payment_amount", "requester_notifications_enabled", "pass_template",
})


def clone_space(space, *, actor, copy_booking_rules=False, idempotency_key=None):
    """Check, copy the images with no lock, then lock again and create the copy."""
    from rest_framework.exceptions import ValidationError
    if type(copy_booking_rules) is not bool:
        raise ValidationError({"copy_booking_rules": gettext("Must be a boolean.")})
    request = (space.pk, actor, copy_booking_rules, idempotency_key)
    with transaction.atomic(durable=True):
        source, _submission, prior = _admit(*request)
    if prior is not None:
        return prior
    # The space's gate is checked and held for the copies and the commit; no row lock while storage works.
    with boundary_tenant_write(source.makerspace_id):
        assets = ClaimedCopies()
        try:
            clone_id = prepare_images(source, assets)
            with clone_transaction(assets):
                source, submission, prior = _admit(*request)
                if prior is None:
                    return _create(source, submission, clone_id, assets, actor, copy_booking_rules)
        except BaseException:
            if not assets.committed:
                assets.cleanup()
            raise
        assets.cleanup()  # a concurrent request with the same key created the copy first
        return prior


def _admit(space_id, actor, copy_booking_rules, idempotency_key):
    source = _locked_space(space_id)
    booking_authority.require_tenant(actor, source.makerspace)
    require_feature(source, "bookings.clone")
    if source.payment_amount:  # decision 2301: a copy of a priced room creates a price, as creating one does
        _require_price_authority(actor, source.makerspace_id)
    submission = SubmissionKey.parse(
        idempotency_key, actor=actor, operation="booking.space_cloned",
        payload={"source_id": source.pk, "copy_booking_rules": copy_booking_rules},
    )
    if submission is not None:
        prior = BookableSpace.objects.filter(
            makerspace=source.makerspace, clone_key_fingerprint=submission.key,
        ).first()
        if prior is not None:
            if prior.clone_payload_fingerprint != submission.payload:
                raise IdempotencyKeyReused()
            return source, submission, prior
    from apps.managed_hosting.extra_quotas import check_extra_quota
    check_extra_quota(source.makerspace, "bookable_spaces")  # decision 284: a copy is a new bookable space
    return source, submission, None


def _create(source, submission, clone_id, assets, actor, copy_booking_rules):
    values = copy_fields(source, COPY_FIELDS)
    values["name"] = source.name[:193].rstrip() + " (copy)"
    values["custom_form"] = _canonical_form(values["custom_form"], stored=values["custom_form"])
    if copy_booking_rules:
        # Rules are MANAGE_BOOKINGS authority, already required above.
        values.update(copy_fields(source, RULE_FIELDS))
    clone = BookableSpace(
        pk=clone_id, makerspace=source.makerspace, created_by=actor, is_active=True, is_public=False,
        machine_type=_machine_type(source.makerspace, source.machine_type_id), **values,
    )
    if submission is not None:
        clone.clone_key_fingerprint = submission.key
        clone.clone_payload_fingerprint = submission.payload
    _validate(clone)
    clone.save(force_insert=True)
    clone.image_key = assets.copy_image(
        source.makerspace, cover_image(source, clone), storage=storage) or None
    if clone.image_key:
        clone.save(update_fields=["image_key", "updated_at"])
    # BK-F registers its website copier; it must leave the new page unreleased.
    copy_extensions("bookings", source, clone, assets)
    _audit(clone, actor, "booking.space_cloned", clone,
           {"source_space_id": source.pk, "copy_booking_rules": copy_booking_rules})
    return clone
