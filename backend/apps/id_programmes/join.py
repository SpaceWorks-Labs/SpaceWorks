"""The public join page (SPEC §5.2): a signed-in, active account asks for a card.

The email comes from the account, never the form; one request per account or email;
the photo follows the programme's photo mode. The name comes from the account and
the holder can choose to prefill mapped answers from Saved details.
With approval off the card is approved straight away. A holder needs no membership of the
host space (Q-I7).
"""
from django.utils.translation import gettext
import uuid

from django.db import transaction
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.card_designs.images import ALLOWED, MAX_UPLOAD_BYTES
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.servability import is_servable, servable_queryset
from apps.organizations.models import Organization
from apps.space_controls.errors import SpaceSuspended

from .cards import add
from .models import IdProgramme, IdProgrammeCard


def open_programmes(organization_slug, *, programme_slug=None):
    from apps.card_designs.switches import programmes_on
    rows = IdProgramme.objects.filter(
        organization__slug=organization_slug, organization__is_active=True,
        organization__review_status=Organization.ReviewStatus.APPROVED, organization__public_profile_enabled=True,
        status="active", archived_at__isnull=True,
    ).select_related("organization", "makerspace")
    if programme_slug is not None:
        rows = rows.filter(slug=programme_slug)
    return [row for row in servable_queryset(rows, relation="makerspace") if programmes_on(row.makerspace)]


def programme_by_slug(organization_slug, slug):
    row = next(iter(open_programmes(organization_slug, programme_slug=slug)), None)
    if row is None:
        raise NotFound()
    return row


def require_joiner(user):
    if not user.is_authenticated or not user.is_active or getattr(user, "access_status", "active") != "active":
        raise PermissionDenied(gettext("Sign in with an active account to join."))


def photo_key(programme):
    return f"card-photos/{programme.makerspace_id}/{uuid.uuid4().hex}"


def presign_photo(programme, content_type, size=None):
    from apps.card_designs.storage import presign_staging
    if programme.photo_mode == "none":
        raise ValidationError({"detail": gettext("This programme does not take photos.")})
    if content_type not in ALLOWED:
        raise ValidationError({"content_type": gettext("Upload a PNG, JPEG or WebP photo.")})
    key = photo_key(programme)
    return {"object_key": key, "content_type": content_type, **presign_staging(key, content_type, MAX_UPLOAD_BYTES, **({"exact_bytes": size} if size is not None else {}))}


@transaction.atomic
def join(user, programme, *, answers, photo_object_key="", photo_consent=False):
    from apps.card_designs.photos import finalize
    from apps.card_designs.switches import programmes_on
    require_joiner(user)
    try:
        space = lock_makerspace(programme.makerspace_id, role="write", no_key=True)
    except SpaceSuspended:  # paused after the page was read: the public is not told, as for any hidden host
        raise NotFound() from None
    organization = Organization.objects.select_for_update(no_key=True).filter(
        pk=programme.organization_id, is_active=True, public_profile_enabled=True,
        review_status=Organization.ReviewStatus.APPROVED,
    ).first()
    if organization is None:
        raise NotFound()
    programme = IdProgramme.objects.select_for_update().filter(pk=programme.pk, organization=organization,
                                                                 makerspace=space).first()
    if programme is None or not is_servable(space) or not programmes_on(space):
        raise NotFound()
    if programme.archived_at or programme.status != IdProgramme.Status.ACTIVE or not programme.registration_open:
        raise ValidationError({"detail": gettext("This programme is not taking requests right now.")})
    if IdProgrammeCard.objects.filter(programme=programme, user=user).exists():
        raise ValidationError({"detail": gettext("You already asked to join this programme.")})
    if programme.photo_mode == "none" and photo_object_key:
        raise ValidationError({"detail": gettext("This programme does not take photos.")})
    if programme.photo_mode == "required" and not photo_object_key:
        raise ValidationError({"photo": gettext("This programme needs a photo.")})
    name = user.display_name or user.get_full_name() or user.username
    card = add(user, programme, name=name, email=user.email, answers=answers, source=IdProgrammeCard.Source.FORM,
               user=user)
    if photo_object_key:
        finalize(user, "programme_card", card, object_key=photo_object_key, consent=photo_consent)
        card.refresh_from_db()
    return card

