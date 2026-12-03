"""UX-PRO-FIX-2 (DEEP-UX-3 A11): narrow the staff payment ledger to charges with money sent back.

`refunded=true` keeps rows whose succeeded, un-amended refunds sum above zero -- the same
`refunded_amount` annotation the ledger already shows -- so a part-refunded charge appears too.
It only NARROWS the already-scoped queryset; any other value is refused, never ignored.
"""
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework.exceptions import ValidationError

REFUNDED_PARAMETER = OpenApiParameter(
    "refunded", OpenApiTypes.STR, enum=["true"],
    description="`true` lists only charges with a succeeded refund (fully or partly refunded).",
)


def narrow_refunded(queryset, params):
    raw = params.get("refunded", "")
    if not raw:
        return queryset
    if raw != "true":
        raise ValidationError({"refunded": gettext("Use refunded=true or leave it out.")})
    return queryset.filter(refunded_amount__gt=0)
