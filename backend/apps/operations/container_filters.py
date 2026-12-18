"""Server search for the container list (UX-PRO-FIX-2, R3).

Pickers and the Containers screen used to fetch up to 1000 containers and filter them in the
browser, so a space past that cap lost rows and every option rendered at once. These filters only
NARROW the tenant- and action-scoped queryset the view already built.
"""
from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter

CONTAINER_FILTER_PARAMETERS = [
    OpenApiParameter("q", str, required=False, description="Label, code or location contains this text."),
    OpenApiParameter("active", str, required=False, enum=["true", "false"],
                     description="`true` for active containers only, `false` for inactive ones."),
    OpenApiParameter("page_size", int, required=False, description="Rows per page (at most 1000)."),
]


def narrow_containers(queryset, params):
    if term := (params.get("q") or "").strip()[:100]:
        queryset = queryset.filter(Q(label__icontains=term) | Q(code__icontains=term) | Q(location__icontains=term))
    if (active := params.get("active")) in ("true", "false"):
        queryset = queryset.filter(is_active=active == "true")
    return queryset
