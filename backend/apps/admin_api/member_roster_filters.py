"""The roster's own search, role, account standing and join-date filters."""
from datetime import date

from django.db.models import Q
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.core.ascii_int import ascii_int


def _more_roster_filters(queryset, params):
    """Decision 242 (PE4): name/email search, role, account standing and join-date filters."""
    if term := (params.get("q") or "").strip():
        queryset = queryset.filter(
            Q(user__username__icontains=term) | Q(user__first_name__icontains=term)
            | Q(user__last_name__icontains=term) | Q(user__email__icontains=term))
    if (role_id := ascii_int(params.get("role"))) is not None:
        queryset = queryset.filter(Q(assigned_role_id=role_id) | Q(additional_roles__role_id=role_id)).distinct()
    if params.get("standing") in ("active", "restricted", "suspended"):
        queryset = queryset.filter(user__access_status=params["standing"])
    for key, lookup in (("joined_after", "created_at__date__gte"), ("joined_before", "created_at__date__lte")):
        if params.get(key):
            try:
                queryset = queryset.filter(**{lookup: date.fromisoformat(params[key])})
            except ValueError as exc:
                raise ValidationError({key: gettext("Use an ISO 8601 date.")}) from exc
    return queryset
