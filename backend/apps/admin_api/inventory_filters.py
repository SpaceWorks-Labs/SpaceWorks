from django.utils.translation import gettext
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.core.ascii_int import ascii_int
from apps.admin_api.list_options import identity_filter
from apps.inventory.public_availability import limited_stock_filter
from apps.inventory.search import apply_q


def apply_inventory_list_filters(queryset, query_params):
    selected_id = identity_filter(query_params)
    if selected_id is not None:
        queryset = queryset.filter(pk=selected_id)
    out_of_stock = query_params.get("out_of_stock", "")
    if out_of_stock not in {"", "true", "false"}:
        raise ValidationError({"out_of_stock": gettext("Use true or false.")})
    if out_of_stock == "true":
        queryset = queryset.filter(available_quantity=0)
    elif out_of_stock == "false":
        queryset = queryset.filter(available_quantity__gt=0)
    archived = query_params.get("archived", "")
    low_stock = query_params.get("low_stock", "")
    if archived == "all":  # the console's own word for both; documented beside "omitted"
        archived = ""
    for field, value in (("archived", archived), ("low_stock", low_stock)):
        if value not in {"", "true", "false"}:
            raise ValidationError({field: gettext("Use true or false.")})
    if archived in {"true", "false"}:
        queryset = queryset.filter(is_archived=(archived == "true"))
    if (category_id := ascii_int(query_params.get("category"))) is not None:  # decision 242: IN9
        queryset = queryset.filter(category_id=category_id)
    q = (query_params.get("q") or "").strip()
    if q:
        # Full-text + trigram over the product's own columns (apps/inventory/search.py); the
        # category name is not in the vector, so it stays a plain match ORed in.
        matched = apply_q(queryset, q).values("pk")
        queryset = queryset.filter(Q(pk__in=matched) | Q(category__name__icontains=q))
    if low_stock == "true":
        queryset = queryset.filter(limited_stock_filter())
    return queryset
