"""Optional filters for the public machine lists, applied before pagination.

The public page used to filter kinds and training only within the 24 machines it
had fetched, so a match on page 2 read as "no machines match" (decision 2100).
Both parameters are optional; without them the lists answer exactly as before.
"""

from django.db.models import Exists, OuterRef
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination

from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled
from .models import CertificationType

KIND_MAX_LENGTH = 200  # MachineType.name max_length
_BOOLEANS = {"true": True, "1": True, "false": False, "0": False}

KIND_PARAMETER = OpenApiParameter(
    "kind", OpenApiTypes.STR, OpenApiParameter.QUERY, required=False,
    description="Only machines whose machine type has exactly this name (the `machine_type.name` shown "
                "in each row and in `kinds`). Applied before pagination.",
)
TRAINING_PARAMETER = OpenApiParameter(
    "training_required", OpenApiTypes.BOOL, OpenApiParameter.QUERY, required=False,
    description="`true`: only machines that publish their training rule and require service training; "
                "`false`: only machines that publish it and do not. Applied before pagination.",
)


def kind_param(request):
    raw = request.query_params.get("kind")
    if raw is None or not raw.strip():
        return None
    if len(raw) > KIND_MAX_LENGTH:
        raise ValidationError({"kind": gettext("Machine kind is too long.")})
    return raw.strip()


def training_param(request):
    raw = request.query_params.get("training_required")
    if raw is None or raw == "":
        return None
    value = _BOOLEANS.get(raw.strip().lower())
    if value is None:
        raise ValidationError({"training_required": gettext("Use true or false.")})
    return value


def public_kinds(queryset):
    """Every machine kind in the unfiltered public list, so the kind buttons cover all pages."""
    rows = queryset.order_by().values_list("machine_type__name", "machine_type__icon").distinct()
    return [{"name": name, "icon": icon} for name, icon in sorted(set(rows))]


def filter_kind(queryset, request):
    kind = kind_param(request)
    return queryset if kind is None else queryset.filter(machine_type__name=kind)


def filter_training(queryset, request, space):
    """Mirror of ``public_detail.training``: only machines that publish the rule match either value."""
    wanted = training_param(request)
    if wanted is None:
        return queryset
    published = queryset.filter(public_fields__contains=["training"])
    if not feature_enabled(space, "machines.certifications"):
        return published.none() if wanted else published
    required = Exists(rbac.scope_public_catalogue(CertificationType.objects.all(), space).filter(
        machine_type_id=OuterRef("machine_type_id"), is_active=True, is_required_for_service=True,
    ))
    return published.filter(required if wanted else ~required)


class PublicMachinePagination(PageNumberPagination):
    """The standard envelope plus ``kinds``, read from the view after it built the list."""

    def paginate_queryset(self, queryset, request, view=None):
        self.kinds = getattr(view, "public_kinds", [])
        return super().paginate_queryset(queryset, request, view)

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        response.data["kinds"] = self.kinds
        return response

    def get_paginated_response_schema(self, schema):
        envelope = super().get_paginated_response_schema(schema)
        envelope["properties"]["kinds"] = {
            "type": "array",
            "description": "Every machine kind on the public list, whatever the filters and page.",
            "items": {"type": "object", "required": ["name", "icon"],
                      "properties": {"name": {"type": "string"}, "icon": {"type": "string"}}},
        }
        return envelope
