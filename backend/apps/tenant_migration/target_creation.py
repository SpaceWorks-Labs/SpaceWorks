"""Create the target tenant from source content plus target-owned projection."""

from django.core.exceptions import ValidationError
from django.core.validators import validate_slug
from django.utils.crypto import get_random_string
from django.utils.translation import gettext

from apps.makerspaces.models import Makerspace, MakerspaceMembershipSettings

from .archive_stream import database_value
from .object_fields import rewrite_object_fields
from .omitted_fields import OMITTED_FIELD_RECONSTRUCTIONS, OmittedFieldDisposition
from .target_projection import TARGET_FIELD_PROJECTION


def validate_target_identity(identity):
    if set(identity) - {"name", "slug"}:
        raise ValidationError(gettext("Only name and slug may be overridden."), code="invalid")
    result = {}
    for name, value in identity.items():
        limit = Makerspace._meta.get_field(name).max_length
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise ValidationError(
                gettext("Enter a nonempty name or slug within the allowed length."), code="invalid"
            )
        result[name] = value.strip()
    if "slug" in result:
        validate_slug(result["slug"])
    return result


def create_target_makerspace(
    archive, job, *, target_identity=None, object_key_map=None
):
    source = next(archive.rows("makerspaces.Makerspace"))
    identity = validate_target_identity(target_identity or {})
    values = {}
    for field in Makerspace._meta.local_concrete_fields:
        if field.primary_key or field.name in {"created_by", "archived_by"}:
            continue
        if field.attname in source:
            values[field.name] = database_value(field, source[field.attname])
        else:
            values[field.name] = _omitted_value(field)
    for (label, name), policy in TARGET_FIELD_PROJECTION.items():
        if label == "makerspaces.Makerspace":
            values[name] = policy.resolved_value(label, name)
    values.update(identity)
    values["created_by"] = None
    values["archived_by"] = None
    values["lifecycle_state"] = Makerspace.LifecycleState.IMPORTING
    values["slug"] = _available_slug(values["slug"], job)
    rewrite_object_fields(Makerspace, values, object_key_map or {})
    if Makerspace.objects.filter(public_code=values["public_code"]).exists():
        values["public_code"] = _fresh_value(Makerspace._meta.get_field("public_code"))
    target = Makerspace.objects.create(**values)
    if next(archive.rows("makerspaces.MakerspaceMembershipSettings"), None) is not None:
        # The creation signal seeds a mutable admission-policy placeholder. The
        # archive supplies its replacement through the normal materializer, which
        # remaps default_plan and resets admission authority before insertion.
        # Both operations are inside the materialization transaction; no tenant
        # can observe a missing policy or a partially imported configuration.
        MakerspaceMembershipSettings.objects.filter(makerspace=target).delete()
    return target


def _omitted_value(field):
    disposition = OMITTED_FIELD_RECONSTRUCTIONS[("makerspaces.Makerspace", field.name)]
    if disposition is OmittedFieldDisposition.FRESH:
        return _fresh_value(field)
    if disposition is OmittedFieldDisposition.DERIVED:
        return field.get_default()
    if disposition is OmittedFieldDisposition.EMPTY_STRING:
        return ""
    if disposition is OmittedFieldDisposition.NULL:
        return None
    raise ValueError(f"Unsupported Makerspace reconstruction for {field.name}.")


def _available_slug(source_slug, job):
    limit = Makerspace._meta.get_field("slug").max_length
    source_slug = source_slug[:limit]
    validate_slug(source_slug)
    if not Makerspace.objects.filter(slug=source_slug).exists():
        return source_slug
    suffix = f"-import-{str(job.pk)[:8]}"
    base = f"{source_slug[:limit - len(suffix)].rstrip('-')}{suffix}"
    if not Makerspace.objects.filter(slug=base).exists():
        return base
    return f"{base[:limit - 9]}-{get_random_string(8).lower()}"


def _fresh_value(field):
    for _attempt in range(16):
        value = field.get_default()
        if not field.model._base_manager.filter(**{field.name: value}).exists():
            return value
    raise RuntimeError(
        f"Could not generate a unique value for {field.model._meta.label}.{field.name}."
    )
