"""Create, change, close and delete ID programmes (SPEC §4.3, §5.2). Every change audited.

A programme is hosted by a space its organisation OWNS (Q12: not possible otherwise).
Deleting is allowed only while no card was ever approved; otherwise archive it (decision
219(h)): it is closed and hidden from active lists, and its cards keep verifying until
revoked or expired (Q10).
"""
import hashlib
import json
from datetime import date

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext, gettext_lazy
from django.db import transaction
from django.db.models import Q
from django.utils.text import slugify
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.audit import services as audit

from .holder_notices import tell
from .models import IdProgramme, IdProgrammeCard
from .numbering import prefix_from, validate_prefix
from .questions import validate_schema

EDITABLE = ("name", "description", "registration_open", "requires_approval", "id_prefix", "validity_mode",
            "valid_until", "validity_days", "photo_mode", "form_schema", "public_verify", "email_daily_cap", "status")
PRESETS = {
    "students": {"name": "Student ID", "requires_approval": True, "photo_mode": "required", "validity_mode": "days",
                 "validity_days": 365},
    "volunteers": {"name": "Volunteer ID", "requires_approval": True, "photo_mode": "optional"},
    "staff": {"name": "Staff ID", "requires_approval": True, "photo_mode": "required"},
}


def require_owner(organization, makerspace):
    from apps.organizations.models import OrganizationMakerspace
    if not OrganizationMakerspace.objects.filter(organization=organization, makerspace=makerspace,
                                                 relationship="owner").exists():
        raise ValidationError({"makerspace_id": gettext("Programmes are hosted by a space this organisation owns.")})


def _clean(values, current=None):
    data = dict(values)
    if "id_prefix" in data:
        validate_prefix(data["id_prefix"])
    if "form_schema" in data:
        data["form_schema"] = validate_schema(data["form_schema"])
    mode = data.get("validity_mode", current.validity_mode if current else "none")
    if mode == "fixed_date" and data.get("valid_until", getattr(current, "valid_until", None)) in (None, date.min, date.max):
        raise ValidationError({"valid_until": gettext("Choose the date cards stop being valid.")})
    days = data.get("validity_days", getattr(current, "validity_days", None))
    if (mode == "days" or ("validity_days" in data and days is not None)) and (
        type(days) is not int or not 1 <= days <= 3650
    ):
        raise ValidationError({"validity_days": gettext("Choose a validity from 1 to 3650 days.")},
                              code="invalid_validity_days")
    status = data.get("status", current.status if current else "draft")
    if status != "active":
        data["registration_open"] = False
    return data


def _unique_slug(organization, name):
    base = slugify(name)[:70] or "programme"
    slug, n = base, 2
    while IdProgramme.objects.filter(organization=organization, slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


@transaction.atomic
def create(actor, organization, makerspace, values):
    from apps.accounts import rbac
    from apps.card_designs.resolution import get_or_create
    from apps.organizations.models import Organization

    makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
    organization = Organization.objects.select_for_update(no_key=True).get(pk=organization.pk)
    require_owner(organization, makerspace)
    if not rbac.can(actor, rbac.Action.MANAGE_ID_PROGRAMMES, makerspace.pk):
        raise PermissionDenied(gettext("You cannot create programmes for this space."))
    preset = PRESETS.get(values.get("preset", ""), {})
    data = _clean({**preset, **values})
    data.setdefault("name", preset.get("name", "ID programme"))
    if IdProgramme.objects.filter(organization=organization, name__iexact=data["name"], archived_at__isnull=True).exists():
        raise ValidationError({"name": gettext("A programme with this name already exists.")}, code="duplicate_name")
    data.setdefault("id_prefix", prefix_from(data["name"]))
    programme = IdProgramme.objects.create(organization=organization, makerspace=makerspace, created_by=actor,
                                           slug=_unique_slug(organization, data["name"]),
                                           **{key: value for key, value in data.items() if key in EDITABLE})
    get_or_create(makerspace, "id_programme", actor=actor, programme=programme)
    audit.record(actor, "id_programme.created", makerspace=makerspace, target=programme,
                 meta={"programme_id": programme.pk})
    return programme


def settings_version(programme):
    """P7-F9: a token for the editable settings, read with the programme and sent back on PATCH. It changes when a
    setting or the archive state does, never when approving a card bumps `next_sequence` (unlike `updated_at`)."""
    values = {key: getattr(programme, key) for key in (*EDITABLE, "archived_at")}
    raw = json.dumps(values, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class StaleProgrammeVersion(Exception):
    """The PATCH carried a version that no longer matches: the view answers 409 `stale_version` with `programme`."""

    def __init__(self, programme):
        super().__init__("stale_version")
        self.programme = programme


@transaction.atomic
def update(actor, programme, values, *, expected_version=None):
    lock_makerspaces((programme.makerspace_id,), role="write")
    programme = IdProgramme.objects.select_for_update().get(pk=programme.pk)
    # Absent = today's last-write-wins for older clients; present and stale = refuse, nothing written.
    if expected_version is not None and expected_version != settings_version(programme):
        raise StaleProgrammeVersion(programme)
    if programme.archived_at is not None and values.get("status") == IdProgramme.Status.ACTIVE:
        raise ValidationError({"status": gettext("Restore this programme from the archive before reopening it.")})
    data = _clean(values, programme)
    changed = [key for key, value in data.items() if key in EDITABLE and getattr(programme, key) != value]
    for key in changed:
        setattr(programme, key, data[key])
    if changed:
        programme.save()
        action_fields = "fields_updated" if changed == ["form_schema"] else "updated"
        if action_fields == "fields_updated":
            audit.record(actor, "id_programme.fields_updated", makerspace=programme.makerspace, target=programme,
                         meta={"programme_id": programme.pk})
        else:
            audit.record(actor, "id_programme.updated", makerspace=programme.makerspace, target=programme,
                         meta={"programme_id": programme.pk, "fields": changed})
        if programme.status == "closed" and "status" in changed:
            audit.record(actor, "id_programme.closed", makerspace=programme.makerspace, target=programme,
                         meta={"programme_id": programme.pk})
    return programme


class ArchiveInstead(APIException):
    status_code = 409
    default_code = "archive_instead"
    default_detail = {"code": "archive_instead",
                      "detail": gettext_lazy("Cards in this programme were approved. Archive it instead of deleting it.")}


def was_used(programme):
    return IdProgrammeCard.objects.filter(programme=programme).filter(
        Q(sequence__isnull=False) | Q(issued_at__isnull=False) | (Q(id_number__isnull=False) & ~Q(id_number=""))
    ).exists()


def _has_published_design(programme):
    """Deleting a programme cascades its CardDesigns; a published one reached holders (219(h))."""
    from apps.card_designs.models import CardDesign
    return CardDesign.objects.filter(programme=programme).filter(
        Q(published_revision__isnull=False) | Q(published_at__isnull=False)).exists()


@transaction.atomic
def delete(actor, programme):
    """Hard delete only while no card was ever approved (decision 219(h)); else 409."""
    # Lock the programme and every card first: an approval committing mid-delete would otherwise
    # cascade an approved card away after was_used() had already said no.
    from apps.card_designs.photos import remove

    lock_makerspaces((programme.makerspace_id,), role="write", serialize=True)
    programme = get_object_or_404(IdProgramme.objects.select_for_update(), pk=programme.pk,
                                  makerspace_id=programme.makerspace_id)
    list(IdProgrammeCard.objects.select_for_update().filter(programme=programme).values_list("pk", flat=True))
    if was_used(programme) or _has_published_design(programme):
        raise ArchiveInstead()
    for card in programme.cards.exclude(photo_object_key="").iterator():
        remove(actor, "programme_card", card)
    # Who still waits: they asked, hold an account, or were sent an invite. A rejected applicant already knows.
    waiting = list(programme.cards.filter(status="pending").filter(
        Q(user__isnull=False) | Q(source=IdProgrammeCard.Source.FORM) | ~Q(invite_digest="")))
    if waiting:
        tell(programme.makerspace, waiting, removed=True)
    audit.record(actor, "id_programme.deleted", makerspace=programme.makerspace, target=programme,
                 meta={"programme_id": programme.pk})
    programme.delete()


@transaction.atomic
def archive(actor, programme):
    """Close the programme and hide it from active lists; every card and its history stays."""
    from django.utils import timezone
    lock_makerspaces((programme.makerspace_id,), role="write")
    programme = IdProgramme.objects.select_for_update().get(pk=programme.pk)
    if programme.archived_at is not None:
        return programme
    was_closed = programme.status == IdProgramme.Status.CLOSED
    programme.archived_at = timezone.now()
    programme.registration_open = False
    if programme.status == IdProgramme.Status.ACTIVE:
        programme.status = IdProgramme.Status.CLOSED
    programme.save(update_fields=["archived_at", "registration_open", "status", "updated_at"])
    if not was_closed and programme.status == IdProgramme.Status.CLOSED:
        audit.record(actor, "id_programme.closed", makerspace=programme.makerspace, target=programme,
                     meta={"programme_id": programme.pk})
    audit.record(actor, "id_programme.archived", makerspace=programme.makerspace, target=programme,
                 meta={"programme_id": programme.pk})
    return programme


@transaction.atomic
def unarchive(actor, programme):
    """Back into the active list, still closed: reopening registration is a separate change."""
    lock_makerspaces((programme.makerspace_id,), role="write")
    programme = IdProgramme.objects.select_for_update().get(pk=programme.pk)
    if programme.archived_at is None:
        return programme
    programme.archived_at = None
    programme.save(update_fields=["archived_at", "updated_at"])
    audit.record(actor, "id_programme.unarchived", makerspace=programme.makerspace, target=programme,
                 meta={"programme_id": programme.pk})
    return programme
