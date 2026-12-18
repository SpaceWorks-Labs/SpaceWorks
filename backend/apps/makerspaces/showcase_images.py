"""Banner and gallery images of a project, through the existing public-image pipeline (decision 981).

The upload itself is the existing presign (`POST /member/profile/image`): the object lands on the shared
public-image bucket, is charged to the space whose namespace minted the key, and `finalize_upload` plus
`sniff_is_valid_image` re-check size, type and content before a key is attached. This module only adds the
two attach shapes. The banner stays `AccountProject.image_key`; gallery images are `ProjectImage` rows.

A teammate may attach images (decision 981): the key must be minted in a space the CALLER belongs to, the
bytes are charged to that space, and a key can never be attached to two holders.
"""

from django.db import transaction
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.evidence.storage import StorageUnavailable
from apps.inventory import public_image_storage
from apps.makerspaces import limits

from . import profile_images
from .models import MakerspaceMembership
from .models_showcase import MAX_GALLERY_IMAGES, ProjectImage
from .showcase_project_write import editable_project


class ImageStorageUnavailable(Exception):
    """Object storage could not be reached; the view answers 503."""


def vet_key(user, object_key):
    """Check ownership and content of an uploaded key and move it to its final name. Raises ValidationError."""
    key_space = profile_images.space_for_key(object_key)
    own_account_key = object_key.startswith(profile_images.account_key_prefix(user))
    if not own_account_key and (key_space is None or not MakerspaceMembership.all_tracks.filter(
            user=user, status="active", makerspace=key_space).exists()):
        raise ValidationError({"object_key": gettext("Image object key is outside your makerspaces.")})
    if not public_image_storage.is_safe_object_key(object_key):
        raise ValidationError({"object_key": gettext("Invalid image object key.")})
    if public_image_storage.public_image_key_in_use(key_space.pk if key_space else 0, object_key):
        raise ValidationError({"object_key": gettext("This image is already in use.")})
    try:
        result = public_image_storage.finalize_upload(object_key)
    except StorageUnavailable as exc:
        raise ImageStorageUnavailable from exc
    if result.status != "ok":
        if result.status in {"empty", "too_large"}:
            _discard(object_key)
        raise ValidationError({"object_key": public_image_storage.finalize_error_message(result)})
    try:
        valid = public_image_storage.sniff_is_valid_image(object_key)
    except StorageUnavailable as exc:
        raise ImageStorageUnavailable from exc
    if not valid:
        _discard(object_key)
        raise ValidationError({"object_key": gettext("Uploaded file is not a valid image.")})


def _discard(object_key):
    public_image_storage.delete_object(object_key)
    public_image_storage.delete_object(public_image_storage.staging_key(object_key))


def _audit(user, project, what):
    audit.record(user, "member.project_image_changed", target=user, meta={"project_id": project.pk, "what": what})


@transaction.atomic
def set_banner(user, pk, object_key):
    project = editable_project(user, pk)
    profile_images._swap(project.profile, project, "image_key", object_key, project=project)
    _audit(user, project, "banner_set" if object_key else "banner_cleared")
    return project


@transaction.atomic
def add_gallery_image(user, pk, object_key, caption=""):
    project = editable_project(user, pk)
    size = public_image_storage.object_size(object_key)
    space = profile_images.space_for_key(object_key, lock=True)
    type(project.profile).objects.select_for_update().get(pk=project.profile_id)
    project = editable_project(user, pk, lock=True)
    if public_image_storage.public_image_key_in_use(space.pk if space else 0, object_key):
        raise ValidationError({"object_key": gettext("This image is already in use.")})
    if project.gallery.count() >= MAX_GALLERY_IMAGES:
        raise ValidationError({"object_key": gettext("At most 12 gallery images are allowed.")})
    if space is not None:
        limits.charge_upload(space, size or 0, object_key=object_key)
    ProjectImage.objects.create(project=project, image_key=object_key, caption=caption,
                                position=project.gallery.count())
    _audit(user, project, "gallery_added")
    return project


@transaction.atomic
def remove_gallery_image(user, pk, image_id):
    project = editable_project(user, pk, lock=True)
    image = ProjectImage.objects.select_for_update().filter(project=project, pk=image_id).first()
    if image is None:
        raise Http404
    key = image.image_key
    image.delete()
    profile_images._release(key)
    _audit(user, project, "gallery_removed")
    return project
