"""Decision 960 (item 4): write services for dimensions and values. Every write is audited (ids only) and
runs under the makerspace row lock with `membership.groupings` re-checked, so a switch flipped mid-request wins."""
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.audit import services as audit
from apps.groupings.models import KIND_TREE, GroupingDimension, GroupingValue
from apps.makerspaces.membership_features import require_membership_feature_locked

MAX_DIMENSIONS = 12
MAX_VALUES = 500
MAX_DEPTH = 4


class GroupingError(APIException):
    status_code = 400

    def __init__(self, code, detail):
        super().__init__({"code": code, "detail": detail}, code=code)


def locked_space(space_or_id, feature="groupings"):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    space_id = getattr(space_or_id, "pk", space_or_id)
    assert_write_allowed(space_id)
    return require_membership_feature_locked(space_id, feature)


def _unique_slug(queryset, name, fallback):
    base = slugify(name)[:50] or fallback
    slug, n = base, 2
    while queryset.filter(slug=slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def _require_free_dimension_name(dimension, name):
    clash = GroupingDimension.objects.filter(makerspace_id=dimension.makerspace_id, archived_at__isnull=True,
                                             name__iexact=name).exclude(pk=dimension.pk)
    if clash.exists():
        raise GroupingError("grouping_name_taken", gettext("A dimension with this name already exists."))


def _require_free_value_name(value, name):
    clash = GroupingValue.objects.filter(dimension_id=value.dimension_id, parent_id=value.parent_id,
                                         archived_at__isnull=True, name__iexact=name).exclude(pk=value.pk)
    if clash.exists():
        raise GroupingError("grouping_name_taken", gettext("A value with this name already exists here."))


def create_dimension(actor, space, *, name, kind="list", ask_on_join=False, required_on_join=False, sort_order=0):
    with transaction.atomic():
        space = locked_space(space)
        rows = GroupingDimension.objects.filter(makerspace=space)
        if rows.filter(archived_at__isnull=True).count() >= MAX_DIMENSIONS:
            raise GroupingError("grouping_dimension_limit", gettext("A space can have at most %(n)d dimensions.")
                                % {"n": MAX_DIMENSIONS})
        if rows.filter(archived_at__isnull=True, name__iexact=name).exists():
            raise GroupingError("grouping_name_taken", gettext("A dimension with this name already exists."))
        dimension = GroupingDimension.objects.create(
            makerspace=space, name=name, slug=_unique_slug(rows, name, "dimension"), kind=kind,
            ask_on_join=ask_on_join or required_on_join, required_on_join=required_on_join, sort_order=sort_order)
        audit.record(actor, "grouping.dimension_created", makerspace=space, target=dimension,
                     meta={"dimension_id": dimension.pk, "kind": kind})
        return dimension


def update_dimension(actor, dimension, changes):
    allowed = {"name", "ask_on_join", "required_on_join", "sort_order"}
    with transaction.atomic():
        space = locked_space(dimension.makerspace_id)
        dimension = GroupingDimension.objects.select_for_update().get(pk=dimension.pk, makerspace=space)
        changed = []
        if "name" in changes and dimension.archived_at is None:
            _require_free_dimension_name(dimension, changes["name"])
        for key, value in changes.items():
            if key in allowed and getattr(dimension, key) != value:
                setattr(dimension, key, value)
                changed.append(key)
        if dimension.required_on_join and not dimension.ask_on_join:
            dimension.ask_on_join = True
        if changed:
            dimension.save()
            audit.record(actor, "grouping.dimension_updated", makerspace=space, target=dimension,
                         meta={"dimension_id": dimension.pk, "fields": sorted(changed)})
        return dimension


def set_dimension_archived(actor, dimension, archived):
    with transaction.atomic():
        space = locked_space(dimension.makerspace_id)
        dimension = GroupingDimension.objects.select_for_update().get(pk=dimension.pk, makerspace=space)
        if (dimension.archived_at is not None) == archived:
            return dimension
        if not archived:
            if GroupingDimension.objects.filter(makerspace=space, archived_at__isnull=True).count() >= MAX_DIMENSIONS:
                raise GroupingError("grouping_dimension_limit", gettext("A space can have at most %(n)d dimensions.")
                                    % {"n": MAX_DIMENSIONS})
            _require_free_dimension_name(dimension, dimension.name)  # a live twin took the name while it was archived
        dimension.archived_at = timezone.now() if archived else None
        dimension.save(update_fields=["archived_at", "updated_at"])
        if archived:
            audit.record(actor, "grouping.dimension_archived", makerspace=space, target=dimension,
                         meta={"dimension_id": dimension.pk})
        else:
            audit.record(actor, "grouping.dimension_restored", makerspace=space, target=dimension,
                         meta={"dimension_id": dimension.pk})
        return dimension


def _path(parent, slug):
    return f"{parent.path if parent else '/'}{slug}/"


def create_value(actor, dimension, *, name, parent_id=None, sort_order=0):
    with transaction.atomic():
        space = locked_space(dimension.makerspace_id)
        dimension = GroupingDimension.objects.select_for_update().get(pk=dimension.pk, makerspace=space)
        if dimension.archived_at is not None:
            raise GroupingError("grouping_dimension_archived", gettext("This dimension is archived."))
        values = GroupingValue.objects.filter(dimension=dimension)
        if values.count() >= MAX_VALUES:
            raise GroupingError("grouping_value_limit", gettext("This dimension has too many values."))
        parent = None
        if parent_id is not None:
            if dimension.kind != KIND_TREE:
                raise GroupingError("grouping_not_a_tree", gettext("Only a tree dimension has nested values."))
            parent = values.filter(pk=parent_id, archived_at__isnull=True).first()
            if parent is None:
                raise GroupingError("grouping_parent_missing", gettext("Choose a parent in this dimension."))
            if parent.path.count("/") - 1 >= MAX_DEPTH:
                raise GroupingError("grouping_depth", gettext("Values can nest at most %(n)d levels.")
                                    % {"n": MAX_DEPTH})
        siblings = values.filter(parent=parent, archived_at__isnull=True)
        if siblings.filter(name__iexact=name).exists():
            raise GroupingError("grouping_name_taken", gettext("A value with this name already exists here."))
        slug = _unique_slug(values, name, "value")
        value = GroupingValue.objects.create(
            makerspace=space, dimension=dimension, parent=parent, name=name, slug=slug,
            path=_path(parent, slug), sort_order=sort_order)
        audit.record(actor, "grouping.value_created", makerspace=space, target=value,
                     meta={"value_id": value.pk, "dimension_id": dimension.pk, "parent_id": parent_id})
        return value


def update_value(actor, value, changes):
    with transaction.atomic():
        space = locked_space(value.makerspace_id)
        value = GroupingValue.objects.select_for_update().get(pk=value.pk, makerspace=space)
        changed = []
        if "name" in changes and value.archived_at is None:
            _require_free_value_name(value, changes["name"])
        for key in ("name", "sort_order"):
            if key in changes and getattr(value, key) != changes[key]:
                setattr(value, key, changes[key])
                changed.append(key)
        if changed:
            value.save()
            audit.record(actor, "grouping.value_updated", makerspace=space, target=value,
                         meta={"value_id": value.pk, "fields": sorted(changed)})
        return value


def set_value_archived(actor, value, archived):
    with transaction.atomic():
        space = locked_space(value.makerspace_id)
        value = GroupingValue.objects.select_for_update().get(pk=value.pk, makerspace=space)
        if (value.archived_at is not None) == archived:
            return value
        if archived and GroupingValue.objects.filter(parent=value, archived_at__isnull=True).exists():
            raise GroupingError("grouping_value_has_children", gettext("Archive the values beneath it first."))
        if not archived and value.parent_id and value.parent.archived_at is not None:
            raise GroupingError("grouping_parent_archived", gettext("Restore the parent value first."))
        if not archived:
            _require_free_value_name(value, value.name)
        value.archived_at = timezone.now() if archived else None
        value.save(update_fields=["archived_at", "updated_at"])
        if archived:
            audit.record(actor, "grouping.value_archived", makerspace=space, target=value,
                         meta={"value_id": value.pk})
        else:
            audit.record(actor, "grouping.value_restored", makerspace=space, target=value,
                         meta={"value_id": value.pk})
        return value
