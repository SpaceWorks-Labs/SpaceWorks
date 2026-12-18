"""Validation and cross-model ownership checks for public image keys."""

from django.utils.translation import gettext
from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.maker_formats import normalise_declared_mime
from apps.maker_formats.legacy import extension_from_name


def public_image_key_in_use(
    makerspace_id, object_key, *, product_id=None, machine_id=None, event_id=None,
    series_id=None,
    profile_id=None, project_id=None, makerspace_field="",
    account_profile_id=None, account_project_id=None,
):
    from apps.events.models import Event, EventSeries
    from apps.inventory.models import InventoryProduct
    from apps.machines.models import Machine
    from apps.makerspaces.models import (
        AccountProfile, AccountProject, Makerspace, MemberProfile, MemberProject,
    )

    products = InventoryProduct.objects.filter(
        makerspace_id=makerspace_id, image_key=object_key
    )
    if product_id is not None:
        products = products.exclude(pk=product_id)
    if products.exists():
        return True
    machines = Machine.objects.filter(
        makerspace_id=makerspace_id, image_key=object_key
    )
    if machine_id is not None:
        machines = machines.exclude(pk=machine_id)
    if machines.exists():
        return True
    events = Event.objects.filter(makerspace_id=makerspace_id, image_key=object_key)
    if event_id is not None:
        events = events.exclude(pk=event_id)
    if events.exists():
        return True
    series = EventSeries.objects.filter(makerspace_id=makerspace_id, image_key=object_key)
    if series_id is not None:
        series = series.exclude(pk=series_id)
    if series.exists():
        return True
    profiles = MemberProfile.objects.filter(
        membership__makerspace_id=makerspace_id, avatar_key=object_key
    )
    if profile_id is not None:
        profiles = profiles.exclude(pk=profile_id)
    if account_profile_id is not None:
        # Per-membership pointer rows mirror their account's avatar (`mirror_avatar`); they are the
        # same owner's copy of the key, never a second claimant.
        profiles = profiles.exclude(
            membership__user__in=AccountProfile.objects.filter(pk=account_profile_id).values("user"))
    if profiles.exists():
        return True
    projects = MemberProject.objects.filter(
        profile__membership__makerspace_id=makerspace_id, image_key=object_key
    )
    if project_id is not None:
        projects = projects.exclude(pk=project_id)
    if projects.exists():
        return True
    # Account-level profiles (decision 305) are not makerspace-scoped, but their keys carry the
    # space id of the namespace they were uploaded into, so a key match is the whole test.
    account_profiles = AccountProfile.objects.filter(avatar_key=object_key)
    if account_profile_id is not None:
        account_profiles = account_profiles.exclude(pk=account_profile_id)
    if account_profiles.exists():
        return True
    account_projects = AccountProject.objects.filter(image_key=object_key)
    if account_project_id is not None:
        account_projects = account_projects.exclude(pk=account_project_id)
    if account_projects.exists():
        return True
    # Decisions 978-982: a project's gallery images are account-level holders of the same keys.
    from apps.makerspaces.models_showcase import ProjectImage

    if ProjectImage.objects.filter(image_key=object_key).exists():
        return True
    makerspace_query = Makerspace.objects.filter(pk=makerspace_id)
    if makerspace_field == "logo_key":
        return makerspace_query.filter(cover_image_key=object_key).exists()
    if makerspace_field == "cover_image_key":
        return makerspace_query.filter(logo_key=object_key).exists()
    return makerspace_query.filter(
        Q(logo_key=object_key) | Q(cover_image_key=object_key)
    ).exists()


def public_url(object_key):
    if not object_key:
        return ""
    if settings.PUBLIC_IMAGE_BASE_URL:
        return f"{settings.PUBLIC_IMAGE_BASE_URL.rstrip('/')}/{object_key}"
    return (
        f"{settings.AWS_S3_PUBLIC_ENDPOINT_URL.rstrip('/')}/"
        f"{settings.PUBLIC_IMAGE_BUCKET}/{object_key}"
    )


def ext_for(content_type, filename):
    extension = extension_from_name(filename)
    ext = ".jpg" if extension in {"jfif", "jpe"} else f".{extension}"
    content_type = normalise_declared_mime(content_type, ext)
    allowed_exts = settings.PUBLIC_IMAGE_ALLOWED_MIME.get(content_type)
    if not allowed_exts:
        raise ValidationError({"content_type": gettext("Unsupported public image content type.")})
    if ext not in allowed_exts:
        raise ValidationError(
            {"filename": gettext("Filename extension does not match the content type.")}
        )
    return ext
